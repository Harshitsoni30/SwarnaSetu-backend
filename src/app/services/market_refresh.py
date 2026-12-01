import logging
import sys
import threading
import time

from app.services.market_rates import MarketRateService

logger = logging.getLogger(__name__)
REFRESH_SECONDS = 60


def start_nebula_refresh(service: MarketRateService) -> None:
    if "pytest" in sys.modules:
        return
    threading.Thread(target=_loop, args=(service,), name="nebula-refresh", daemon=True).start()


def _loop(service: MarketRateService) -> None:
    while True:
        _once(service)
        time.sleep(REFRESH_SECONDS)


def _once(service: MarketRateService) -> None:
    try:
        stored = service.store_changes("nebula")
    except Exception:
        logger.exception("nebula refresh failed")
        return
    if stored:
        logger.info("nebula refresh stored %s changed rates", stored)
