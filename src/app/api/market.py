from typing import Annotated

from fastapi import APIRouter, Header, Query

from app.schemas.market import (
    CitiesResponse,
    CityUpdate,
    RateResponse,
    RatesResponse,
    RefreshResponse,
    SourceResponse,
    SourcesResponse,
)
from app.services.market_rates import MarketRateService, PublicRate


def build_market_router(service: MarketRateService) -> APIRouter:
    router = APIRouter(tags=["market"])

    @router.get("/market-rates", response_model=RatesResponse)
    def rates(
        city: str | None = None,
        authorization: Annotated[str | None, Header()] = None,
    ) -> RatesResponse:
        user_id = service.authenticate(authorization)
        selected, rows = service.list_rates(user_id, city)
        return RatesResponse(city=selected, rates=[_rate(row) for row in rows])

    @router.get("/market-rates/cities", response_model=CitiesResponse)
    def cities(authorization: Annotated[str | None, Header()] = None) -> CitiesResponse:
        user_id = service.authenticate(authorization)
        names, selected = service.list_cities(user_id)
        return CitiesResponse(cities=names, selected=selected)

    @router.put("/market-rates/city", response_model=CitiesResponse)
    def save_city(
        body: CityUpdate,
        authorization: Annotated[str | None, Header()] = None,
    ) -> CitiesResponse:
        user_id = service.authenticate(authorization)
        selected = service.save_city(user_id, body.city)
        names, _current = service.list_cities(user_id)
        return CitiesResponse(cities=names, selected=selected)

    @router.get("/market-rates/sources", response_model=SourcesResponse)
    def sources(authorization: Annotated[str | None, Header()] = None) -> SourcesResponse:
        user_id = service.authenticate(authorization)
        return SourcesResponse(
            sources=[
                SourceResponse(name=row.name, market_type=row.market_type, connected=row.connected)
                for row in service.list_sources(user_id)
            ],
        )

    @router.get("/market-rates/history", response_model=RatesResponse)
    def history(
        city: str | None = None,
        metal: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
        authorization: Annotated[str | None, Header()] = None,
    ) -> RatesResponse:
        user_id = service.authenticate(authorization)
        selected, rows = service.history(user_id, city, metal, limit, offset)
        return RatesResponse(city=selected, rates=[_rate(row) for row in rows])

    @router.post("/market-rates/refresh", response_model=RefreshResponse)
    def refresh(
        refresh_token: Annotated[
            str | None,
            Header(alias="APP_MARKET_REFRESH_TOKEN"),
        ] = None,
    ) -> RefreshResponse:
        return RefreshResponse(stored=service.refresh(refresh_token))

    return router


def _rate(row: PublicRate) -> RateResponse:
    return RateResponse(
        metal=row.metal,
        purity=row.purity,
        market_type=row.market_type,
        city=row.city,
        price=row.price,
        currency=row.currency,
        unit=row.unit,
        source=row.source,
        source_timestamp=row.source_timestamp,
        status=row.status,
        change_percent=row.change_percent,
        contract=row.contract,
        expiry=row.expiry,
    )
