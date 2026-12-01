from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException

from app.api.auth import build_auth_router
from app.api.health import router as health_router
from app.api.market import build_market_router
from app.core.config import Settings, get_settings
from app.core.errors import (
    auth_error_handler,
    http_exception_handler,
    request_validation_handler,
    unhandled_error_handler,
)
from app.core.logging import configure_logging
from app.db.market_repository import SqlAlchemyRateStore
from app.db.repositories import SqlAlchemyResetCodeRepository, SqlAlchemyUserRepository
from app.db.session import session_factory
from app.domain.market import MarketProvider
from app.services.auth import AuthService, SystemClock
from app.services.auth_errors import AuthError
from app.services.google_accounts import GoogleIdentity, verify_google_id_token
from app.services.market_providers import RefusingProvider
from app.services.market_rates import MarketRateService
from app.services.market_refresh import start_nebula_refresh
from app.services.messages import SmtpSmsSender
from app.services.nebula import NebulaProvider


class _GoogleTokenVerifier:
    def __init__(self, client_ids: set[str]) -> None:
        self._client_ids = client_ids

    def verify(self, token: str) -> GoogleIdentity:
        return verify_google_id_token(token, self._client_ids)


def create_app(
    settings: Settings | None = None,
    auth_service: AuthService | None = None,
    market_service: MarketRateService | None = None,
) -> FastAPI:
    resolved = settings if settings is not None else get_settings()
    configure_logging(resolved.log_level)
    started: dict[str, MarketRateService | None] = {"market": None}

    @asynccontextmanager
    async def lifespan(_application: FastAPI):
        market_service_running = started["market"]
        if market_service_running is not None:
            start_nebula_refresh(market_service_running)
        yield

    application = FastAPI(title=resolved.app_name, lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["Accept", "Authorization", "Content-Type"],
    )
    application.add_exception_handler(AuthError, auth_error_handler)
    application.add_exception_handler(HTTPException, http_exception_handler)
    application.add_exception_handler(RequestValidationError, request_validation_handler)
    application.add_exception_handler(Exception, unhandled_error_handler)
    application.include_router(health_router)
    service = auth_service if auth_service is not None else _auth_service(resolved)
    if service is not None:
        application.include_router(build_auth_router(service))
    market = market_service if market_service is not None else _market_service(resolved)
    if market is not None:
        application.include_router(build_market_router(market))
    if market_service is None:
        started["market"] = market
    return application


def _auth_service(settings: Settings) -> AuthService | None:
    if not settings.database_url.strip():
        return None
    factory = session_factory(settings.database_url)
    return AuthService(
        users=SqlAlchemyUserRepository(factory),
        codes=SqlAlchemyResetCodeRepository(factory),
        secret=settings.token_secret,
        clock=SystemClock(),
        sender=SmtpSmsSender(settings),
        google=_GoogleTokenVerifier(set(settings.google_audiences())),
        environment=settings.environment,
    )


def _market_service(settings: Settings) -> MarketRateService | None:
    if not settings.database_url.strip() or not settings.token_secret.strip():
        return None
    factory = session_factory(settings.database_url)
    return MarketRateService(
        rates=SqlAlchemyRateStore(factory),
        cities=SqlAlchemyUserRepository(factory),
        providers=_providers(settings),
        secret=settings.token_secret,
        refresh_token=settings.market_refresh_token,
        default_city=settings.market_default_city,
        clock=SystemClock(),
    )


def _providers(settings: Settings) -> list[MarketProvider]:
    nebula: MarketProvider
    if settings.nebula_api_key.strip():
        nebula = NebulaProvider(settings.nebula_api_key)
    else:
        nebula = RefusingProvider("nebula", "")
    return [
        nebula,
        RefusingProvider("ibja", settings.ibja_access_token),
        RefusingProvider("mcx", settings.mcx_api_key),
        RefusingProvider("metals", settings.metals_api_key),
        RefusingProvider("exchange", settings.exchange_rate_api_key),
    ]


app = create_app()
