import hmac
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from app.domain.market import (
    CITIES,
    MARKET_TYPES,
    METALS,
    CityStore,
    MarketProvider,
    ProviderError,
    Quote,
    RateStore,
    StoredRate,
    normalize,
)
from app.services.auth_errors import AuthError
from app.services.tokens import read_token

SOURCE_CATALOG = (
    ("Hazir", "LOCAL_HAZIR"),
    ("IBJA", "IBJA"),
    ("MCX", "MCX"),
    ("International", "INTERNATIONAL_SPOT"),
)


class Clock(Protocol):
    def now(self) -> datetime: ...


@dataclass(frozen=True)
class PublicRate:
    metal: str
    purity: str
    market_type: str
    city: str | None
    price: Decimal
    currency: str
    unit: str
    source: str
    source_timestamp: datetime
    status: str
    change_percent: Decimal | None
    contract: str | None
    expiry: str | None


@dataclass(frozen=True)
class SourceStatus:
    name: str
    market_type: str
    connected: bool


class MarketRateService:
    def __init__(
        self,
        rates: RateStore,
        cities: CityStore,
        providers: Sequence[MarketProvider],
        secret: str,
        refresh_token: str,
        default_city: str,
        clock: Clock,
    ) -> None:
        self._rates = rates
        self._cities = cities
        self._providers = list(providers)
        self._secret = secret
        self._refresh_token = refresh_token
        self._default_city = default_city if default_city in CITIES else CITIES[0]
        self._clock = clock

    def authenticate(self, authorization: str | None) -> str:
        if authorization is None or not authorization.startswith("Bearer "):
            raise AuthError("invalid_token", "The session token is invalid.", 401)
        token = authorization.removeprefix("Bearer ").strip()
        return read_token(self._secret, token, "access", self._clock.now())

    def list_rates(self, user_id: str, city: str | None) -> tuple[str, list[PublicRate]]:
        selected = self._requested_city(user_id, city)
        return selected, [self._public(row) for row in self._rates.latest(selected)]

    def list_cities(self, user_id: str) -> tuple[list[str], str]:
        return list(CITIES), self.selected_city(user_id)

    def list_sources(self, user_id: str) -> list[SourceStatus]:
        city = self.selected_city(user_id)
        rows = self._rates.latest(city)
        return [
            SourceStatus(
                name=name,
                market_type=market_type,
                connected=any(row.market_type == market_type and not row.stale for row in rows),
            )
            for name, market_type in SOURCE_CATALOG
        ]

    def history(
        self,
        user_id: str,
        city: str | None,
        metal: str | None,
        limit: int,
        offset: int,
    ) -> tuple[str, list[PublicRate]]:
        if metal is not None and metal not in METALS:
            raise AuthError("validation_error", "Choose gold or silver.", 422)
        selected = self._requested_city(user_id, city)
        rows = self._rates.history(selected, metal, limit, offset)
        return selected, [self._public(row) for row in rows]

    def save_city(self, user_id: str, city: str) -> str:
        if city not in CITIES:
            raise AuthError("validation_error", "Choose a supported city.", 422)
        self._cities.set_city(user_id, city)
        return city

    def selected_city(self, user_id: str) -> str:
        saved = self._cities.get_city(user_id)
        if saved in CITIES:
            return saved
        return self._default_city

    def refresh(self, header: str | None) -> int:
        if not self._token_matches(header or ""):
            raise AuthError("invalid_token", "The session token is invalid.", 401)
        stored = 0
        now = self._clock.now()
        for provider in self._providers:
            stored += self._store_provider(provider, now, skip_same=True)
        return stored

    def store_changes(self, source: str) -> int:
        provider = next((item for item in self._providers if item.name == source), None)
        if provider is None:
            return 0
        return self._store_provider(provider, self._clock.now(), skip_same=True)

    def _requested_city(self, user_id: str, city: str | None) -> str:
        if city is None:
            return self.selected_city(user_id)
        if city not in CITIES:
            raise AuthError("validation_error", "Choose a supported city.", 422)
        return city

    def _store_provider(self, provider: MarketProvider, now: datetime, *, skip_same: bool) -> int:
        try:
            quotes = provider.fetch()
        except ProviderError as exc:
            if exc.code == "timeout":
                self._rates.mark_source_stale(provider.name)
            return 0
        stored = 0
        for quote in quotes:
            normalized = normalize(quote)
            if normalized is None or normalized.market_type not in MARKET_TYPES:
                continue
            if skip_same and self._already_stored(normalized):
                continue
            self._rates.add(normalized, now, stale=False)
            stored += 1
        return stored

    def _already_stored(self, quote: Quote) -> bool:
        city = quote.city or CITIES[0]
        for row in self._rates.latest(city):
            if _same_quote(row, quote):
                return True
        return False

    def _public(self, row: StoredRate) -> PublicRate:
        prior = self._rates.previous(row)
        return PublicRate(
            metal=row.metal,
            purity=row.purity,
            market_type=row.market_type,
            city=row.city,
            price=row.price,
            currency=row.currency,
            unit=row.unit,
            source=row.source,
            source_timestamp=row.source_timestamp,
            status="stale" if row.stale else "live",
            change_percent=_change(row, prior),
            contract=row.details.get("contract"),
            expiry=row.details.get("expiry"),
        )

    def _token_matches(self, header: str) -> bool:
        expected = self._refresh_token
        if not expected.strip() or not header:
            return False
        try:
            return hmac.compare_digest(header, expected)
        except (TypeError, ValueError):
            return False


def _same_quote(row: StoredRate, quote: Quote) -> bool:
    return (
        row.source == quote.source
        and row.metal == quote.metal
        and row.purity == quote.purity
        and row.market_type == quote.market_type
        and row.unit == quote.unit
        and row.price == quote.price
        and row.city == quote.city
    )


def _change(current: StoredRate, prior: StoredRate | None) -> Decimal | None:
    if prior is None or prior.price == 0:
        return None
    percent = (current.price - prior.price) / prior.price * Decimal(100)
    return percent.quantize(Decimal("0.01"))
