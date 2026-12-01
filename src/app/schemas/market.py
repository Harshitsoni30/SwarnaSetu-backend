from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class RateResponse(BaseModel):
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


class RatesResponse(BaseModel):
    city: str
    rates: list[RateResponse]


class CitiesResponse(BaseModel):
    cities: list[str]
    selected: str


class SourceResponse(BaseModel):
    name: str
    market_type: str
    connected: bool


class SourcesResponse(BaseModel):
    sources: list[SourceResponse]


class CityUpdate(BaseModel):
    city: str


class RefreshResponse(BaseModel):
    stored: int
