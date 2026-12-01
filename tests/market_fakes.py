import uuid
from datetime import datetime
from decimal import Decimal

from app.domain.market import ProviderError, Quote, StoredRate


class MemoryRates:
    def __init__(self) -> None:
        self.rows: list[StoredRate] = []

    def add(self, quote: Quote, fetched_at: datetime, *, stale: bool) -> StoredRate:
        row = StoredRate(
            id=str(uuid.uuid4()),
            metal=quote.metal,
            purity=quote.purity,
            market_type=quote.market_type,
            city=quote.city,
            price=quote.price,
            currency=quote.currency,
            unit=quote.unit,
            source=quote.source,
            source_timestamp=quote.source_timestamp,
            fetched_at=fetched_at,
            stale=stale,
            details=dict(quote.details),
        )
        self.rows.append(row)
        return row

    def latest(self, city: str) -> list[StoredRate]:
        found: dict[tuple[str, str, str, str, str], StoredRate] = {}
        for row in self._visible(city):
            key = _key(row)
            current = found.get(key)
            if current is None or row.source_timestamp > current.source_timestamp:
                found[key] = row
        return list(found.values())

    def history(self, city: str, metal: str | None, limit: int, offset: int) -> list[StoredRate]:
        rows = [row for row in self._visible(city) if metal is None or row.metal == metal]
        rows.sort(key=lambda row: row.source_timestamp, reverse=True)
        return rows[offset : offset + limit]

    def relabel(self, source: str, old_type: str, new_type: str) -> None:
        self.rows = [
            _retitled(row, new_type) if _matches(row, source, old_type) else row
            for row in self.rows
        ]

    def mark_source_stale(self, source: str) -> None:
        self.rows = [_stale(row) if row.source == source else row for row in self.rows]

    def previous(self, rate: StoredRate) -> StoredRate | None:
        matches = [
            row
            for row in self.rows
            if _key(row) == _key(rate) and row.source_timestamp < rate.source_timestamp
        ]
        if not matches:
            return None
        return max(matches, key=lambda row: row.source_timestamp)

    def _visible(self, city: str) -> list[StoredRate]:
        return [row for row in self.rows if _matches_city(row, city)]


class MemoryCities:
    def __init__(self) -> None:
        self.cities: dict[str, str] = {}

    def get_city(self, user_id: str) -> str | None:
        return self.cities.get(user_id)

    def set_city(self, user_id: str, city: str) -> None:
        self.cities[user_id] = city


class FakeProvider:
    def __init__(
        self,
        name: str,
        quotes: list[Quote] | None = None,
        error: str | None = None,
    ) -> None:
        self.name = name
        self.quotes = quotes or []
        self.error = error

    def fetch(self) -> list[Quote]:
        if self.error is not None:
            raise ProviderError(self.error)
        return self.quotes


def quote(
    metal: str,
    price: str,
    unit: str,
    market_type: str = "LOCAL_HAZIR",
    city: str | None = "Indore",
    purity: str | None = None,
    currency: str = "INR",
    source: str = "hazir",
    when: datetime | None = None,
    details: dict[str, str] | None = None,
) -> Quote:
    return Quote(
        metal=metal,
        purity=purity or ("24K" if metal == "gold" else "999"),
        market_type=market_type,
        city=city,
        price=Decimal(price),
        currency=currency,
        unit=unit,
        source=source,
        source_timestamp=when or datetime.fromisoformat("2026-11-26T04:54:00+00:00"),
        details=details or {},
    )


def _matches(row: StoredRate, source: str, market_type: str) -> bool:
    return row.source == source and row.market_type == market_type


def _matches_city(row: StoredRate, city: str) -> bool:
    if row.market_type == "INTERNATIONAL_SPOT":
        return True
    if row.market_type == "MCX":
        return row.city is None or row.city == city
    return row.city == city


def _key(rate: StoredRate) -> tuple[str, str, str, str, str]:
    return (rate.metal, rate.purity, rate.market_type, rate.city or "", rate.source)


def _retitled(row: StoredRate, market_type: str) -> StoredRate:
    return StoredRate(
        id=row.id,
        metal=row.metal,
        purity=row.purity,
        market_type=market_type,
        city=row.city,
        price=row.price,
        currency=row.currency,
        unit=row.unit,
        source=row.source,
        source_timestamp=row.source_timestamp,
        fetched_at=row.fetched_at,
        stale=row.stale,
        details=row.details,
    )


def _stale(row: StoredRate) -> StoredRate:
    return StoredRate(
        id=row.id,
        metal=row.metal,
        purity=row.purity,
        market_type=row.market_type,
        city=row.city,
        price=row.price,
        currency=row.currency,
        unit=row.unit,
        source=row.source,
        source_timestamp=row.source_timestamp,
        fetched_at=row.fetched_at,
        stale=True,
        details=row.details,
    )
