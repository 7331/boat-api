from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import override

import httpx2
import stamina


class RetryTransport(httpx2.AsyncBaseTransport):
    """Sends a GET or DELETE again after a 429, a 5xx, a timeout or a lost connection."""

    def __init__(self, *, transport: httpx2.AsyncBaseTransport, retry_total: int) -> None:
        self.transport = transport
        self.retry_total = retry_total

    @override
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.method not in {"GET", "DELETE"}:
            return await self.transport.handle_async_request(request)
        try:
            async for attempt in stamina.retry_context(
                on=choose_wait,
                attempts=self.retry_total + 1,
                timeout=None,
                wait_initial=0.5,
                wait_jitter=0.5,
                name=f"boat_{request.method.lower()}",
            ):
                with attempt:
                    return await self.send_once(request)
        except httpx2.HTTPStatusError as error:
            return error.response
        raise AssertionError("stamina returns a reply or raises the last error")

    async def send_once(self, request: httpx2.Request) -> httpx2.Response:
        response = await self.transport.handle_async_request(request)
        if response.status_code == httpx2.codes.TOO_MANY_REQUESTS or response.is_server_error:
            # Reading the body gives the connection back before the next try.
            await response.aread()
            raise httpx2.HTTPStatusError(f"Boat answered {response.status_code}", request=request, response=response)
        return response

    @override
    async def aclose(self) -> None:
        await self.transport.aclose()


def choose_wait(error: BaseException) -> bool | timedelta:
    """Whether to try again, and how long Boat wants us to wait if it says so."""
    match error:
        case httpx2.HTTPStatusError(response=response):
            return read_retry_after(response) or True
        case httpx2.TimeoutException() | httpx2.NetworkError() | httpx2.RemoteProtocolError():
            return True
        case _:
            return False


def read_retry_after(response: httpx2.Response, /, *, longest: timedelta = timedelta(minutes=2)) -> timedelta | None:
    """Boat's `Retry-After`, which is a number of seconds or a date. `None` when it asks for no wait."""
    if (value := response.headers.get("Retry-After")) is None:
        return None
    if value.isascii() and value.isdigit():
        # As a float, because a very long number is too big for a `timedelta`.
        return timedelta(seconds=min(float(value), longest.total_seconds())) or None
    try:
        until = parsedate_to_datetime(value)
    except ValueError:
        return None
    wait = (until if until.tzinfo else until.replace(tzinfo=UTC)) - datetime.now(UTC)
    return min(wait, longest) if wait > timedelta() else None
