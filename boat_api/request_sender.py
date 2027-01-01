from collections.abc import Awaitable

import httpx2


class RequestSender:
    """Waits for Boat's reply, and keeps the API key and the request body off every error HTTPX2 raises."""

    async def send(self, call: Awaitable[httpx2.Response]) -> httpx2.Response:
        try:
            response = await call
        except httpx2.RequestError as error:
            # HTTPX2 quotes a header it cannot send, and that can be the API key.
            reason = "the request is not valid HTTP" if type(error) is httpx2.LocalProtocolError else str(error)
            failure = type(error)(reason, request=self.strip_request(error.request))
        else:
            self.raise_for_status(response)
            return response
        # Outside the `except` block, so the first error and its request don't stay attached as the context.
        raise failure

    def raise_for_status(self, response: httpx2.Response) -> None:
        """The error keeps Boat's reply, so callers can still read its error code and Retry-After."""
        if response.is_success:
            return
        headers = response.headers.copy()
        # The body is already unpacked.
        headers.pop("Content-Encoding", None)
        httpx2.Response(
            response.status_code,
            headers=headers,
            content=response.content,
            request=self.strip_request(response.request),
        ).raise_for_status()

    def strip_request(self, request: httpx2.Request) -> httpx2.Request:
        return httpx2.Request(request.method, request.url)
