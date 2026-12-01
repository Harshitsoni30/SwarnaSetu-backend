from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.domain.market import ProviderError, normalize
from app.services.nebula import NebulaProvider

STAMP = "2026-11-26T07:30:00.000Z"


def _gold() -> dict[str, object]:
    return {
        "success": True,
        "timestamp": STAMP,
        "prices": {
            "gold24k": {"basePricePerGram": 14162, "priceFor10g": 145864, "currency": "INR"},
            "gold22k": {"basePricePerGram": 12982, "pricePerGram": 13371},
        },
    }


def _silver() -> dict[str, object]:
    return {
        "success": True,
        "timestamp": STAMP,
        "prices": {
            "silver": {"basePricePerGram": "220.24", "pricePerKg": 226848, "currency": "INR"},
        },
    }


def test_nebula_maps_board_rates_for_gold_24k_and_silver() -> None:
    def transport(path: str, city: str, _rate: str) -> dict[str, object]:
        assert city == "Indore"
        return _gold() if path == "gold_price" else _silver()

    quotes = NebulaProvider("test-key", transport, cities=("Indore",)).fetch()
    stored = [quote for quote in (normalize(item) for item in quotes) if quote is not None]
    gold = next(quote for quote in stored if quote.metal == "gold" and quote.market_type == "MCX")
    hazir = next(quote for quote in stored if quote.market_type == "LOCAL_HAZIR")
    silver = next(quote for quote in stored if quote.metal == "silver")

    assert gold.purity == "24K"
    assert gold.unit == "per_10_gram"
    assert gold.price == Decimal("141620")
    assert gold.city == "Indore"
    assert gold.source_timestamp == datetime(2026, 11, 26, 7, 30, tzinfo=UTC)
    assert hazir.metal == "gold"
    assert hazir.price == Decimal("141620")
    assert silver.purity == "999"
    assert silver.unit == "per_kg"
    assert silver.price == Decimal("220240.00")
    assert silver.market_type == "MCX"


def test_nebula_requests_mumbai_and_delhi_by_their_district_names() -> None:
    seen: list[str] = []

    def transport(_path: str, city: str, _rate: str) -> dict[str, object]:
        seen.append(city)
        return _gold()

    NebulaProvider("test-key", transport, cities=("Mumbai", "Delhi")).fetch()

    assert seen == ["Greater Mumbai"] * 3 + ["New Delhi"] * 3


def test_nebula_skips_an_unknown_city_and_keeps_the_others() -> None:
    def transport(path: str, city: str, _rate: str) -> dict[str, object]:
        if city == "Ratlam":
            raise ProviderError("unknown_city")
        return _gold() if path == "gold_price" else _silver()

    quotes = NebulaProvider("test-key", transport, cities=("Ratlam", "Indore")).fetch()

    assert [quote.city for quote in quotes] == ["Indore", "Indore", "Indore"]


def test_nebula_timeout_is_not_stored() -> None:
    def transport(_path: str, _city: str, _rate: str) -> dict[str, object]:
        raise ProviderError("timeout")

    with pytest.raises(ProviderError) as caught:
        NebulaProvider("test-key", transport, cities=("Indore",)).fetch()

    assert caught.value.code == "timeout"


def test_nebula_asks_for_the_city_board_rate_once_each_day() -> None:
    rates: list[str] = []

    def transport(path: str, _city: str, rate: str) -> dict[str, object]:
        if path == "gold_price":
            rates.append(rate)
        return _gold() if path == "gold_price" else _silver()

    provider = NebulaProvider("test-key", transport, cities=("Indore",))
    provider.fetch()
    provider.fetch()

    assert rates == ["live", "daily", "live"]


def test_nebula_without_a_key_does_not_call_the_vendor() -> None:
    def transport(_path: str, _city: str, _rate: str) -> dict[str, object]:
        raise AssertionError("vendor was called")

    with pytest.raises(ProviderError) as caught:
        NebulaProvider("  ", transport, cities=("Indore",)).fetch()

    assert caught.value.code == "missing_key"
