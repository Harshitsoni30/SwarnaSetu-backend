import json
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import MarketRateRow
from app.domain.market import Quote, StoredRate


class SqlAlchemyRateStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def add(self, quote: Quote, fetched_at: datetime, *, stale: bool) -> StoredRate:
        row = MarketRateRow(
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
            details=json.dumps(quote.details),
        )
        with self._session_factory() as session:
            session.add(row)
            session.commit()
            session.refresh(row)
            return _stored(row)

    def latest(self, city: str) -> list[StoredRate]:
        found: dict[tuple[str, str, str, str, str], StoredRate] = {}
        for row in self._rows(city):
            key = _key(row)
            if key not in found:
                found[key] = row
        return list(found.values())

    def history(self, city: str, metal: str | None, limit: int, offset: int) -> list[StoredRate]:
        rows = [row for row in self._rows(city) if metal is None or row.metal == metal]
        return rows[offset : offset + limit]

    def relabel(self, source: str, old_type: str, new_type: str) -> None:
        with self._session_factory() as session:
            rows = session.scalars(
                select(MarketRateRow).where(
                    MarketRateRow.source == source,
                    MarketRateRow.market_type == old_type,
                )
            )
            for row in rows:
                row.market_type = new_type
            session.commit()

    def mark_source_stale(self, source: str) -> None:
        with self._session_factory() as session:
            rows = session.scalars(select(MarketRateRow).where(MarketRateRow.source == source))
            for row in rows:
                row.stale = True
            session.commit()

    def previous(self, rate: StoredRate) -> StoredRate | None:
        statement = select(MarketRateRow).where(
            MarketRateRow.metal == rate.metal,
            MarketRateRow.purity == rate.purity,
            MarketRateRow.market_type == rate.market_type,
            MarketRateRow.source == rate.source,
            MarketRateRow.source_timestamp < rate.source_timestamp,
        )
        if rate.city is None:
            statement = statement.where(MarketRateRow.city.is_(None))
        else:
            statement = statement.where(MarketRateRow.city == rate.city)
        statement = statement.order_by(MarketRateRow.source_timestamp.desc()).limit(1)
        with self._session_factory() as session:
            row = session.scalar(statement)
            if row is None:
                return None
            return _stored(row)

    def _rows(self, city: str) -> list[StoredRate]:
        statement = (
            select(MarketRateRow)
            .where(
                or_(
                    MarketRateRow.market_type == "INTERNATIONAL_SPOT",
                    and_(
                        MarketRateRow.market_type == "MCX",
                        or_(MarketRateRow.city.is_(None), MarketRateRow.city == city),
                    ),
                    and_(
                        MarketRateRow.city == city,
                        MarketRateRow.market_type.in_(("LOCAL_HAZIR", "IBJA")),
                    ),
                )
            )
            .order_by(MarketRateRow.source_timestamp.desc())
        )
        with self._session_factory() as session:
            return [_stored(row) for row in session.scalars(statement)]


def _stored(row: MarketRateRow) -> StoredRate:
    return StoredRate(
        id=row.id,
        metal=row.metal,
        purity=row.purity,
        market_type=row.market_type,
        city=row.city,
        price=Decimal(row.price),
        currency=row.currency,
        unit=row.unit,
        source=row.source,
        source_timestamp=row.source_timestamp,
        fetched_at=row.fetched_at,
        stale=row.stale,
        details=_details(row.details),
    )


def _details(raw: str) -> dict[str, str]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {str(key): value for key, value in parsed.items() if isinstance(value, str)}


def _key(rate: StoredRate) -> tuple[str, str, str, str, str]:
    return (rate.metal, rate.purity, rate.market_type, rate.city or "", rate.source)
