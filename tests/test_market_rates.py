from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.domain.market import MarketProvider
from app.main import create_app
from app.services.market_providers import RefusingProvider
from app.services.market_rates import MarketRateService
from app.services.tokens import ACCESS_TTL, issue_token
from tests.market_fakes import FakeProvider, MemoryCities, MemoryRates, quote
from tests.support import SECRET, FrozenClock

NOW = datetime(2026, 11, 26, tzinfo=UTC)
USER = "user-1"


def _service(
    providers: list[MarketProvider],
    refresh_token: str = "server-refresh-token",
) -> tuple[MarketRateService, MemoryRates, MemoryCities]:
    rates = MemoryRates()
    cities = MemoryCities()
    service = MarketRateService(
        rates=rates,
        cities=cities,
        providers=providers,
        secret=SECRET,
        refresh_token=refresh_token,
        default_city="Indore",
        clock=FrozenClock(NOW),
    )
    return service, rates, cities


def _client(service: MarketRateService) -> TestClient:
    return TestClient(create_app(Settings(), market_service=service))


def _auth() -> dict[str, str]:
    token = issue_token(SECRET, USER, "access", ACCESS_TTL, NOW)
    return {"Authorization": f"Bearer {token}"}


def test_rates_require_an_access_token() -> None:
    service, _rates, _cities = _service([])

    response = _client(service).get("/market-rates")

    assert response.status_code == 401
    assert response.json()["code"] == "invalid_token"


def test_empty_cache_returns_no_rates() -> None:
    service, _rates, _cities = _service([])

    response = _client(service).get("/market-rates", headers=_auth())

    assert response.status_code == 200
    assert response.json()["city"] == "Indore"
    assert response.json()["rates"] == []


def test_fresh_row_is_live_and_stale_row_keeps_its_timestamp() -> None:
    provider = FakeProvider(
        "hazir",
        [quote("gold", "112300", "per_10_gram"), quote("silver", "142000", "per_kg")],
    )
    service, rates, _cities = _service([provider])
    service.refresh("server-refresh-token")
    rates.mark_source_stale("hazir")

    body = _client(service).get("/market-rates", headers=_auth()).json()

    assert {row["status"] for row in body["rates"]} == {"stale"}
    assert body["rates"][0]["source_timestamp"].startswith("2026-11-26")


def test_refresh_is_rejected_without_the_server_token() -> None:
    service, rates, _cities = _service([FakeProvider("hazir", [quote("gold", "1", "per_10_gram")])])

    response = _client(service).post("/market-rates/refresh")

    assert response.status_code == 401
    assert rates.rows == []


def test_missing_key_and_undocumented_provider_store_nothing() -> None:
    service, rates, _cities = _service(
        [RefusingProvider("nebula", ""), RefusingProvider("ibja", "present-key")],
    )

    stored = service.refresh("server-refresh-token")

    assert stored == 0
    assert rates.rows == []


def test_success_normalizes_units_and_does_not_copy_mcx_into_hazir() -> None:
    provider = FakeProvider(
        "desk",
        [
            quote("gold", "10000", "per_gram", source="desk"),
            quote("silver", "142", "per_gram", source="desk"),
            quote("gold", "113050", "per_10_gram", market_type="MCX", city="Indore", source="mcx"),
            quote(
                "gold",
                "50",
                "per_gram",
                market_type="LOCAL_HAZIR",
                city="Bhopal",
                source="desk",
            ),
            quote("copper", "10", "per_gram", source="desk"),
        ],
    )
    service, _rates, _cities = _service([provider])

    assert service.refresh("server-refresh-token") == 3
    body = _client(service).get("/market-rates", headers=_auth()).json()

    assert _has_price(body, "gold", "LOCAL_HAZIR", "100000")
    assert _has_price(body, "silver", "LOCAL_HAZIR", "142000")
    assert _has_price(body, "gold", "MCX", "113050")
    local = [row for row in body["rates"] if row["market_type"] == "LOCAL_HAZIR"]
    assert all(row["city"] == "Indore" for row in local)
    assert sum(1 for row in body["rates"] if row["market_type"] == "MCX") == 1


def test_timeout_marks_the_saved_rate_stale() -> None:
    service, _rates, _cities = _service(
        [FakeProvider("hazir", [quote("gold", "112300", "per_10_gram", source="hazir")])],
    )
    service.refresh("server-refresh-token")
    service._providers = [FakeProvider("hazir", error="timeout")]

    assert service.refresh("server-refresh-token") == 0
    body = _client(service).get("/market-rates", headers=_auth()).json()

    assert body["rates"][0]["status"] == "stale"
    assert body["rates"][0]["source_timestamp"].startswith("2026-11-26")


def test_saved_city_is_restored_and_history_is_paged() -> None:
    moments = [NOW + timedelta(minutes=index) for index in range(25)]
    provider = FakeProvider(
        "hazir",
        [
            quote("gold", str(1000 + index), "per_10_gram", source="hazir", when=moment)
            for index, moment in enumerate(moments)
        ],
    )
    service, _rates, cities = _service([provider])
    service.refresh("server-refresh-token")
    client = _client(service)

    saved = client.put("/market-rates/city", headers=_auth(), json={"city": "Ratlam"})
    cities_body = client.get("/market-rates/cities", headers=_auth()).json()
    history = client.get(
        "/market-rates/history",
        headers=_auth(),
        params={"limit": 20, "city": "Indore"},
    ).json()
    rejected = client.put("/market-rates/city", headers=_auth(), json={"city": "Bhopal"})

    assert saved.json()["selected"] == "Ratlam"
    assert cities_body["selected"] == "Ratlam"
    assert cities.cities[USER] == "Ratlam"
    assert "Ratlam" in cities_body["cities"]
    assert len(history["rates"]) == 20
    assert rejected.status_code == 422


def test_sources_are_disconnected_until_a_fresh_row_exists() -> None:
    service, _rates, _cities = _service([])
    client = _client(service)

    before = client.get("/market-rates/sources", headers=_auth()).json()
    service._providers = [
        FakeProvider("hazir", [quote("gold", "10", "per_10_gram", source="hazir")]),
    ]
    service.refresh("server-refresh-token")
    after = client.get("/market-rates/sources", headers=_auth()).json()

    assert all(row["connected"] is False for row in before["sources"])
    hazir = next(row for row in after["sources"] if row["market_type"] == "LOCAL_HAZIR")
    assert hazir["connected"] is True


def _has_price(body: dict[str, object], metal: str, market_type: str, amount: str) -> bool:
    rates = body["rates"]
    assert isinstance(rates, list)
    return any(
        isinstance(row, dict)
        and row["metal"] == metal
        and row["market_type"] == market_type
        and str(row["price"]).startswith(amount)
        for row in rates
    )
