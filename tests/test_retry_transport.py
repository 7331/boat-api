from collections import deque
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from typing import override
import unittest

import httpx2
import stamina

from boat_api.retry_transport import RetryTransport, choose_wait, read_retry_after


class Retries(unittest.IsolatedAsyncioTestCase):
    @override
    def setUp(self) -> None:
        self.enterContext(stamina.set_testing(testing=True, attempts=10, cap=True))
        self.replies: deque[httpx2.Response | httpx2.RequestError] = deque()
        self.sent: list[str] = []

    def respond(self, request: httpx2.Request) -> httpx2.Response:
        self.sent.append(request.method)
        match self.replies.popleft():
            case httpx2.Response() as reply:
                return reply
            case error:
                raise error

    async def send(self, method: str) -> httpx2.Response:
        transport = RetryTransport(transport=httpx2.MockTransport(self.respond), retry_total=3)
        async with httpx2.AsyncClient(transport=transport) as httpx_client:
            return await httpx_client.request(method, url="https://boat.test/sandboxes")

    async def test_gives_back_the_last_reply_after_three_more_tries(self) -> None:
        self.replies.extend(httpx2.Response(500 + number, text=f"reply {number}") for number in range(5))
        response = await self.send("GET")
        self.assertEqual((response.status_code, response.text), (503, "reply 3"))
        self.assertEqual(len(self.sent), 4)

    async def test_raises_the_last_lost_connection(self) -> None:
        self.replies.extend(httpx2.ReadTimeout(f"timeout {number}") for number in range(5))
        with self.assertRaisesRegex(httpx2.ReadTimeout, "timeout 3"):
            await self.send("DELETE")
        self.assertEqual(len(self.sent), 4)

    async def test_sends_changes_and_client_errors_once(self) -> None:
        for method, status in (("POST", 503), ("PATCH", 429), ("PUT", 500), ("GET", 404)):
            with self.subTest(method=method):
                self.sent.clear()
                self.replies.append(httpx2.Response(status))
                self.assertEqual((await self.send(method)).status_code, status)
                self.assertEqual(self.sent, [method])

    async def test_does_not_repeat_a_request_that_is_not_valid(self) -> None:
        self.replies.append(httpx2.LocalProtocolError("not valid HTTP"))
        with self.assertRaises(httpx2.LocalProtocolError):
            await self.send("GET")
        self.assertEqual(len(self.sent), 1)


class RetryAfter(unittest.TestCase):
    def read(self, value: str) -> timedelta | None:
        return read_retry_after(httpx2.Response(429, headers={"Retry-After": value}))

    def test_waits_as_long_as_boat_asks_up_to_two_minutes(self) -> None:
        for value, wait in (
            ("7", timedelta(seconds=7)),
            ("600", timedelta(minutes=2)),
            ("9" * 400, timedelta(minutes=2)),
            ("0", None),
            ("", None),
            ("soon", None),
            ("-5", None),
            (format_datetime(datetime.now(UTC) - timedelta(hours=1), usegmt=True), None),
            (format_datetime(datetime.now(UTC) + timedelta(hours=1), usegmt=True), timedelta(minutes=2)),
        ):
            with self.subTest(value=value[:40]):
                self.assertEqual(self.read(value), wait)

    def test_no_header_asks_for_no_wait(self) -> None:
        self.assertIsNone(read_retry_after(httpx2.Response(503)))

    def test_reads_a_date(self) -> None:
        wait = self.read(format_datetime(datetime.now(UTC) + timedelta(seconds=60), usegmt=True))
        self.assertIsNotNone(wait)
        if wait is not None:
            self.assertTrue(timedelta(seconds=55) < wait <= timedelta(seconds=60))

    def test_a_429_waits_for_the_time_in_its_header(self) -> None:
        request = httpx2.Request("GET", "https://boat.test/limits")
        for headers, wait in (({"Retry-After": "7"}, timedelta(seconds=7)), ({}, True)):
            with self.subTest(headers=headers):
                response = httpx2.Response(429, headers=headers)
                error = httpx2.HTTPStatusError("slow down", request=request, response=response)
                self.assertEqual(choose_wait(error), wait)


if __name__ == "__main__":
    unittest.main()
