import asyncio
from collections import deque
from decimal import Decimal
from typing import override
import unittest

from boat_api.billing.service import BillingAPI
from boat_api.client import open_httpx_client, parse_error_envelope
from boat_api.commands.models import RunCommandBody
from boat_api.commands.service import CommandsAPI
from boat_api.enums import DeletionStatus, InboundPolicy, NetworkMode, SandboxType, SavedSnapshotStatus
from boat_api.sandboxes.models import (
    CreateSandboxBody,
    ListSandboxesQuery,
    NetworkPolicyBody,
    UpdateSandboxBody,
)
from boat_api.sandboxes.service import SandboxesAPI
from boat_api.snapshots.models import SaveSnapshotBody
from boat_api.snapshots.service import SnapshotsAPI
import httpx
from pydantic import JsonValue, SecretStr, TypeAdapter

API_KEY = SecretStr("boat_test_secret_token_never_log")
SANDBOX_ID = "bx_23456789"
JSON_OBJECT = TypeAdapter(dict[str, JsonValue])


def sandbox_payload(**changes: object) -> dict[str, object]:
    return {
        "id": SANDBOX_ID,
        "name": "rift-cpu-01",
        "state": "ready",
        "type": "default",
        "vcpu": 4,
        "memoryGB": 8,
        "billingMultiplier": 1,
        "ip": "203.0.113.10",
        "labels": {"lane": "rift-cpu"},
        "ttlSeconds": 21600,
        "snapshots": False,
        "monitoring": True,
        **changes,
    }


class OfflineBoat(unittest.IsolatedAsyncioTestCase):
    @override
    async def asyncSetUp(self) -> None:
        self.replies: deque[httpx.Response] = deque()
        self.next_failure: httpx.RequestError | None = None
        self.requests: list[httpx.Request] = []
        client = await self.enterAsyncContext(
            open_httpx_client(
                api_key=API_KEY,
                org="portal-org",
                transport=httpx.MockTransport(self.respond),
            )
        )
        self.sandboxes = SandboxesAPI(httpx_client=client)
        self.commands = CommandsAPI(httpx_client=client)
        self.snapshots = SnapshotsAPI(httpx_client=client)
        self.billing = BillingAPI(httpx_client=client)

    async def respond(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        await asyncio.sleep(0)
        if failure := self.next_failure:
            self.next_failure = None
            raise failure
        return self.replies.popleft()

    async def test_create_sandbox_wire_payload_and_no_post_retry(self) -> None:
        self.replies.append(
            httpx.Response(
                202,
                json={"ok": True, "type": "sandbox.created", "status": "provisioning", "sandbox": sandbox_payload()},
            )
        )
        reply = await self.sandboxes.create_sandbox(
            body=CreateSandboxBody(
                type=SandboxType.DEFAULT,
                name="rift-cpu-01",
                labels={"lane": "rift-cpu"},
                ttl_seconds=21_600,
                no_env=True,
                snapshots=False,
                ci=True,
                fail_fast=True,
                from_snapshot="rift-cpu-base",
                network=NetworkPolicyBody(mode=NetworkMode.OPEN, inbound=InboundPolicy.BOAT_ONLY),
            ),
            idempotency_key="idem-123",
        )
        self.assertEqual(reply.sandbox.id, SANDBOX_ID)
        self.assertEqual(reply.sandbox.memory_gb, 8)
        sent = self.requests[0]
        self.assertEqual(sent.headers["Authorization"], f"Bearer {API_KEY.get_secret_value()}")
        self.assertEqual(sent.headers["X-Boat-Org"], "portal-org")
        self.assertEqual(sent.headers["Idempotency-Key"], "idem-123")
        body = JSON_OBJECT.validate_json(sent.content)
        self.assertEqual(body["from"], "rift-cpu-base")
        self.assertEqual(body["ttlSeconds"], 21_600)
        self.assertEqual(body["noEnv"], True)
        self.assertEqual(body["snapshots"], False)
        self.assertEqual(body["ci"], True)
        self.assertEqual(body["failFast"], True)
        self.assertEqual(body["network"], {"mode": "open", "inbound": "boat-only"})
        self.assertNotIn("setupScript", body)

        self.requests.clear()
        self.replies.append(
            httpx.Response(
                503,
                json={"ok": False, "status": 503, "code": "no_ready_machine", "message": "try again"},
            )
        )
        with self.assertRaises(httpx.HTTPStatusError) as error:
            await self.sandboxes.create_sandbox(body=CreateSandboxBody(fail_fast=True))
        self.assertEqual(len(self.requests), 1)
        envelope = parse_error_envelope(response=error.exception.response)
        self.assertIsNotNone(envelope)
        if envelope is not None:
            self.assertEqual(envelope.code, "no_ready_machine")
        self.assertNotIn(API_KEY.get_secret_value(), repr(error.exception))

    async def test_update_sandbox_preserves_explicit_null_ttl(self) -> None:
        self.replies.extend(
            [
                httpx.Response(200, json={"ok": True, "sandbox": sandbox_payload(ttlSeconds=None)}),
                httpx.Response(200, json={"ok": True, "sandbox": sandbox_payload(ttlSeconds=7200)}),
            ]
        )
        await self.sandboxes.update_sandbox(sandbox_id=SANDBOX_ID, body=UpdateSandboxBody(ttl_seconds=None))
        await self.sandboxes.update_sandbox(
            sandbox_id=SANDBOX_ID,
            body=UpdateSandboxBody(ttl_seconds=7200, extend_only=True),
        )
        first = JSON_OBJECT.validate_json(self.requests[0].content)
        second = JSON_OBJECT.validate_json(self.requests[1].content)
        self.assertIn("ttlSeconds", first)
        self.assertIsNone(first["ttlSeconds"])
        self.assertNotIn("name", first)
        self.assertEqual(second, {"ttlSeconds": 7200, "extendOnly": True})

    async def test_delete_sends_confirmation_header_and_retries_transient_503(self) -> None:
        self.replies.extend(
            [
                httpx.Response(503),
                httpx.Response(
                    202,
                    json={
                        "ok": True,
                        "operation": {
                            "id": "bdop_0123456789abcdef0123456789abcdef",
                            "kind": "sandbox",
                            "targetId": SANDBOX_ID,
                            "status": "processing",
                            "stage": "removing",
                            "attemptCount": 1,
                        },
                    },
                ),
            ]
        )
        operation = await self.sandboxes.delete_sandbox(sandbox_id=SANDBOX_ID)
        self.assertEqual(operation.status, DeletionStatus.PROCESSING)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.requests[0].headers["X-Ascii-Confirm-Delete"], SANDBOX_ID)

    async def test_get_retries_transient_errors_and_not_400(self) -> None:
        self.next_failure = httpx.ConnectError("reset")
        self.replies.extend(
            [
                httpx.Response(502),
                httpx.Response(
                    200,
                    json={"ok": True, "sandboxes": [sandbox_payload()], "pageInfo": {"hasMore": False, "limit": 5}},
                ),
            ]
        )
        page = await self.sandboxes.list_sandboxes(query=ListSandboxesQuery(label="lane=rift-cpu", limit=5))
        self.assertEqual(len(page.sandboxes), 1)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.requests[0].url.params["label"], "lane=rift-cpu")

        self.requests.clear()
        self.replies.append(httpx.Response(404, json={"ok": False, "code": "not_found", "message": "gone"}))
        with self.assertRaises(httpx.HTTPStatusError):
            await self.sandboxes.fetch_sandbox(sandbox_id="bx_missing1")
        self.assertEqual(len(self.requests), 1)

    async def test_commands_snapshots_and_billing_endpoints(self) -> None:
        self.replies.extend(
            [
                httpx.Response(
                    200,
                    json={"ok": True, "success": True, "commandId": "cmd_1", "exitCode": 0, "stdout": "ok\n"},
                ),
                httpx.Response(
                    202,
                    json={
                        "ok": True,
                        "status": "saving",
                        "snapshot": {"name": "rift-cpu-v1", "status": "saving", "type": "default"},
                    },
                ),
                httpx.Response(
                    200,
                    json={
                        "ok": True,
                        "accessTier": "standard",
                        "canStart": True,
                        "activeSandboxes": 0,
                        "maxActiveSandboxes": 100,
                        "maxCreationRequestsPerMinute": 12,
                        "sandboxPlanKey": "box_20",
                        "sandboxPlanDollars": 20,
                        "planIncluded": {"vmHours": 555.56, "vmHoursRemaining": 552.51},
                        "wallet": {"balanceDollars": 0},
                        "machineTypes": [{"type": "large", "available": True, "reason": None}],
                    },
                ),
                httpx.Response(
                    200,
                    json={
                        "ok": True,
                        "sandboxId": SANDBOX_ID,
                        "sandboxType": "default",
                        "billingMultiplier": 1,
                        "since": "2026-12-23T00:00:00Z",
                        "until": "2026-12-23T01:00:00Z",
                        "seconds": 3600,
                        "dollars": 0.036,
                        "secondsPerDollar": 100000,
                        "running": False,
                    },
                ),
                httpx.Response(
                    200,
                    json={
                        "ok": True,
                        "range": "15m",
                        "series": [{"ts": 1_700_000_000_000, "cpuPct": 42.5, "memPct": 31.0, "memUsedMB": 2500}],
                    },
                ),
            ]
        )
        command = await self.commands.run_command(
            sandbox_id=SANDBOX_ID,
            body=RunCommandBody(command="echo ok", timeout_seconds=10),
        )
        self.assertEqual(command.output, "ok")

        snapshot = await self.snapshots.save_snapshot(
            body=SaveSnapshotBody(sandbox_id=SANDBOX_ID, name="rift-cpu-v1", exact=True)
        )
        self.assertEqual(snapshot.status, SavedSnapshotStatus.SAVING)
        self.assertEqual(JSON_OBJECT.validate_json(self.requests[1].content)["exact"], True)

        limits = await self.billing.fetch_limits()
        self.assertEqual(limits.sandbox_plan_key, "box_20")
        self.assertIsNotNone(limits.plan_included)
        if limits.plan_included is not None:
            self.assertEqual(limits.plan_included.vm_hours_remaining, Decimal("552.51"))

        usage = await self.billing.fetch_sandbox_usage(sandbox_id=SANDBOX_ID)
        self.assertEqual(usage.dollars, Decimal("0.036"))

        metrics = await self.billing.fetch_sandbox_metrics(sandbox_id=SANDBOX_ID, window="15m")
        self.assertEqual(metrics.series[0].mem_used_mb, 2500)

    async def test_invalid_client_inputs_fail_before_io(self) -> None:
        with self.assertRaises(ValueError):
            open_httpx_client(api_key=SecretStr("   "))
        for timeout in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                open_httpx_client(api_key=API_KEY, timeout_seconds=timeout)
        with self.assertRaises(ValueError):
            open_httpx_client(api_key=API_KEY, retry_total=-1)
        self.assertIsNone(parse_error_envelope(response=httpx.Response(502, content=b"bad gateway")))
        self.assertFalse(self.requests)


if __name__ == "__main__":
    unittest.main()
