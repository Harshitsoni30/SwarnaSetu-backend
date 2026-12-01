from app.domain.market import ProviderError, Quote


class RefusingProvider:
    """Vendor calls stay closed until that vendor's docs and key both exist.

    A configured key is not enough. This repo has no documented URL or payload
    for Nebula, IBJA, MCX, the spot feed, or the exchange-rate feed.
    """

    def __init__(self, name: str, api_key: str) -> None:
        self.name = name
        self._api_key = api_key

    def fetch(self) -> list[Quote]:
        if not self._api_key.strip():
            raise ProviderError("missing_key")
        raise ProviderError("not_documented")
