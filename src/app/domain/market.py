from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Protocol

CITIES = ("Indore", "Ratlam", "Mumbai", "Ahmedabad", "Jaipur", "Delhi", "Surat")
MARKET_TYPES = ("LOCAL_HAZIR", "IBJA", "MCX", "INTERNATIONAL_SPOT")
METALS = ("gold", "silver")
LOCAL_TYPES = ("LOCAL_HAZIR", "IBJA")


class ProviderError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Quote:
    metal: str
    purity: str
    market_type: str
    city: str | None
    price: Decimal
    currency: str
    unit: str
    source: str
    source_timestamp: datetime
    details: dict[str, str]


@dataclass(frozen=True)
class StoredRate:
    id: str
    metal: str
    purity: str
    market_type: str
    city: str | None
    price: Decimal
    currency: str
    unit: str
    source: str
    source_timestamp: datetime
    fetched_at: datetime
    stale: bool
    details: dict[str, str]


class RateStore(Protocol):
    def add(self, quote: Quote, fetched_at: datetime, *, stale: bool) -> StoredRate: ...

    def latest(self, city: str) -> list[StoredRate]: ...

    def history(
        self,
        city: str,
        metal: str | None,
        limit: int,
        offset: int,
    ) -> list[StoredRate]: ...

    def mark_source_stale(self, source: str) -> None: ...

    def relabel(self, source: str, old_type: str, new_type: str) -> None: ...

    def previous(self, rate: StoredRate) -> StoredRate | None: ...


class CityStore(Protocol):
    def get_city(self, user_id: str) -> str | None: ...

    def set_city(self, user_id: str, city: str) -> None: ...


class MarketProvider(Protocol):
    name: str

    def fetch(self) -> list[Quote]: ...


def normalize(quote: Quote) -> Quote | None:
    if quote.price <= 0 or quote.metal not in METALS or quote.market_type not in MARKET_TYPES:
        return None
    if quote.market_type == "INTERNATIONAL_SPOT":
        return _spot(quote)
    return _inr(quote, _local_unit(quote))


def _local_unit(quote: Quote) -> tuple[Decimal, str] | None:
    if quote.metal == "gold" and quote.unit == "per_10_gram":
        return quote.price, quote.unit
    if quote.metal == "gold" and quote.unit == "per_gram":
        return quote.price * 10, "per_10_gram"
    if quote.metal == "silver" and quote.unit == "per_kg":
        return quote.price, quote.unit
    if quote.metal == "silver" and quote.unit == "per_gram":
        return quote.price * 1000, "per_kg"
    if quote.metal == "silver" and quote.unit == "per_10_gram":
        return quote.price * 100, "per_kg"
    return None


def _inr(quote: Quote, converted: tuple[Decimal, str] | None) -> Quote | None:
    if quote.currency != "INR" or converted is None:
        return None
    if quote.market_type in LOCAL_TYPES and quote.city not in CITIES:
        return None
    price, unit = converted
    details = dict(quote.details)
    if unit != quote.unit:
        details["original_unit"] = quote.unit
        details["original_price"] = format(quote.price, "f")
    return replace(quote, price=price, unit=unit, city=quote.city, details=details)


def _spot(quote: Quote) -> Quote | None:
    if quote.currency != "USD" or quote.unit != "per_oz":
        return None
    return replace(quote, city=None)
