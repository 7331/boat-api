from collections.abc import Generator
from math import inf
from typing import Final, override

import httpx
from httpx_retries import Retry, RetryTransport
from pydantic import SecretStr, ValidationError

from boat_api.models import ErrorEnvelope

DEFAULT_BASE_URL: Final[str] = "https://boat.dev/api/v1"
RETRYABLE_STATUSES: Final[list[int]] = [
    httpx.codes.TOO_MANY_REQUESTS,
    *[code for code in httpx.codes if httpx.codes.is_server_error(code)],
]


class BoatAuth(httpx.Auth):
    """Puts the API key, and the organization if there is one, on every request."""

    def __init__(self, *, api_key: SecretStr, org: str | None = None) -> None:
        if not api_key.get_secret_value().strip():
            raise ValueError("The Boat API key must not be empty")
        self.api_key = api_key
        self.org = org

    @override
    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        request.headers["Authorization"] = f"Bearer {self.api_key.get_secret_value()}"
        if self.org is not None:
            request.headers["X-Boat-Org"] = self.org
        yield request


def open_httpx_client(
    *,
    api_key: SecretStr,
    org: str | None = None,
    base_url: str = DEFAULT_BASE_URL,
    timeout_seconds: float = 15,
    retry_total: int = 3,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    if not 0 < timeout_seconds < inf:
        raise ValueError("The HTTP timeout must be a positive, finite number of seconds")
    if retry_total < 0:
        raise ValueError("The retry count must be zero or positive")
    auth = BoatAuth(api_key=api_key, org=org)
    client_transport = (
        RetryTransport(
            transport=transport,
            retry=Retry(
                total=retry_total,
                backoff_factor=0.5,
                allowed_methods=["GET", "DELETE"],
                status_forcelist=RETRYABLE_STATUSES,
                respect_retry_after_header=True,
            ),
        )
        if retry_total > 0
        else transport
    )
    return httpx.AsyncClient(
        base_url=base_url,
        timeout=httpx.Timeout(timeout_seconds, connect=min(timeout_seconds, 5)),
        auth=auth,
        headers={"Accept": "application/json"},
        transport=client_transport,
    )


def parse_error_envelope(*, response: httpx.Response) -> ErrorEnvelope | None:
    try:
        return ErrorEnvelope.model_validate_json(response.content)
    except ValidationError:
        return None
