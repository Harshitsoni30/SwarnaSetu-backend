import json
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from app.domain.market import CITIES, ProviderError, Quote

BASE_URL = "https://workspace.nebulaapi.com"
# Nebula names some metros by district. The app keeps the shopkeeper's city name.
NEBULA_CITY = {
    "Indore": "Indore",
    "Ratlam": "Ratlam",
    "Mumbai": "Greater Mumbai",
    "Ahmedabad": "Ahmedabad",
    "Jaipur": "Jaipur",
    "Delhi": "New Delhi",
    "Surat": "Surat",
}


class NebulaProvider:
    """Nebula Metals rates for the shopkeeper's cities.

    The live gold and silver prices are MCX-linked.
    Gold's daily price is the city board rate, saved as Hazir.
    Silver has no documented city board rate.
    Prices use the rate before GST.
    """

    name = "nebula"

    def __init__(
        self,
        api_key: str,
        transport: Callable[[str, str, str], dict[str, object]] | None = None,
        cities: tuple[str, ...] = CITIES,
    ) -> None:
        self._api_key = api_key
        self._transport = transport or self._http_get
        self._cities = cities
        self._board_on: str | None = None

    def fetch(self) -> list[Quote]:
        if not self._api_key.strip():
            raise ProviderError("missing_key")
        include_board = self._board_on != _today()
        quotes: list[Quote] = []
        for city in self._cities:
            quotes.extend(self._city_quotes(city, include_board=include_board))
        if include_board and any(quote.market_type == "LOCAL_HAZIR" for quote in quotes):
            self._board_on = _today()
        return quotes

    def _city_quotes(self, city: str, *, include_board: bool) -> list[Quote]:
        nebula_city = NEBULA_CITY.get(city)
        if nebula_city is None:
            return []
        gold = self._load("gold_price", nebula_city, "live", required=True)
        silver = self._load("silver_price", nebula_city, "live", required=True)
        if gold is None or silver is None:
            return []
        quotes = _quotes(city, gold, "MCX") + _quotes(city, silver, "MCX")
        if not include_board:
            return quotes
        board = self._load("gold_price", nebula_city, "daily", required=False)
        if board is not None:
            quotes.extend(_quotes(city, board, "LOCAL_HAZIR"))
        return quotes

    def _load(self, path: str, city: str, rate: str, *, required: bool) -> dict[str, object] | None:
        try:
            return self._transport(path, city, rate)
        except ProviderError as exc:
            if required and exc.code == "timeout":
                raise
            return None

    def _http_get(self, path: str, city: str, rate: str) -> dict[str, object]:
        query = urlencode({"city": city, "rate": rate})
        request = urllib.request.Request(
            f"{BASE_URL}/{path}?{query}",
            headers={"Accept": "application/json", "x-api-key": self._api_key},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                payload = json.loads(response.read().decode())
        except TimeoutError as exc:
            raise ProviderError("timeout") from exc
        except urllib.error.HTTPError as exc:
            code = "unknown_city" if exc.code == 400 else "invalid_payload"
            raise ProviderError(code) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise ProviderError("timeout") from exc
            raise ProviderError("invalid_payload") from exc
        except json.JSONDecodeError as exc:
            raise ProviderError("invalid_payload") from exc
        if not isinstance(payload, dict):
            raise ProviderError("invalid_payload")
        return {str(key): value for key, value in payload.items()}


def _today() -> str:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()


def _quotes(city: str, payload: dict[str, object], market_type: str) -> list[Quote]:
    if payload.get("success") is not True:
        return []
    prices = payload.get("prices")
    if not isinstance(prices, dict):
        return []
    stamped = _timestamp(payload.get("timestamp"))
    gold = _metal(prices.get("gold24k"), "gold", "24K", city, stamped, market_type)
    silver = _metal(prices.get("silver"), "silver", "999", city, stamped, market_type)
    return [quote for quote in (gold, silver) if quote is not None]


def _metal(
    raw: object,
    metal: str,
    purity: str,
    city: str,
    stamped: datetime,
    market_type: str,
) -> Quote | None:
    if not isinstance(raw, dict):
        return None
    price = _decimal(raw.get("basePricePerGram"))
    if price is None or price <= 0:
        return None
    return Quote(
        metal=metal,
        purity=purity,
        market_type=market_type,
        city=city,
        price=price,
        currency="INR",
        unit="per_gram",
        source="nebula",
        source_timestamp=stamped,
        details={"gst": "excluded"},
    )


def _decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        return Decimal(str(value))
    except (ArithmeticError, ValueError):
        return None


def _timestamp(value: object) -> datetime:
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(UTC)
    return datetime.now(UTC)
