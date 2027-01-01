import asyncio
from collections import deque
from datetime import UTC, datetime
from decimal import Decimal
import gzip
from typing import override
import unittest

import httpx2
from pydantic import JsonValue, SecretStr, TypeAdapter

from boat_api.billing.service import BillingAPI
from boat_api.client import open_httpx_client, parse_error_envelope
from boat_api.commands.models import RunCommandBody
from boat_api.commands.service import CommandsAPI
from boat_api.enums import (
    DeletionStatus,
    InboundPolicy,
    NetworkMode,
    SandboxState,
    SandboxType,
    SavedSnapshotStatus,
)
from boat_api.sandboxes.models import (
    CreateSandboxBody,
    ListSandboxesQuery,
    NetworkPolicyBody,
    ResumeSandboxBody,
    StopSandboxBody,
    UpdateSandboxBody,
)
from boat_api.sandboxes.service import SandboxesAPI
from boat_api.snapshots.models import SaveSnapshotBody
from boat_api.snapshots.service import SnapshotsAPI

# constant: two test classes send it and check that no error or log holds it
API_KEY = SecretStr("boat_test_secret_token_never_log")
# constant: `sandbox_payload` and the tests have to name the same sandbox
SANDBOX_ID = "bx_23456789"
# constant: building a TypeAdapter is slow, and many tests read with this one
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


def read_all_text(error: httpx2.HTTPError) -> str:
    """All text reachable from the error, as an error reporter that keeps whole objects would store it."""
    text: list[str] = []
    seen: list[object] = []
    waiting: list[object] = [error]
    while waiting:
        value = waiting.pop()
        if any(value is other for other in seen):
            continue
        seen.append(value)
        match value:
            case str():
                text.append(value)
            case bytes():
                text.append(value.decode("latin-1"))
            case dict():
                waiting.extend((*value.keys(), *value.values()))
            case list() | tuple():
                waiting.extend(value)
            case BaseException():
                waiting.extend((*vars(value).values(), *value.args, value.__cause__, value.__context__))
            case _ if hasattr(value, "__dict__"):
                waiting.extend(vars(value).values())
    return "\n".join(text)


class OfflineBoat(unittest.IsolatedAsyncioTestCase):
    @override
    async def asyncSetUp(self) -> None:
        self.replies: deque[httpx2.Response] = deque()
        self.next_failure: httpx2.RequestError | None = None
        self.requests: list[httpx2.Request] = []
        client = await self.enterAsyncContext(
            open_httpx_client(
                api_key=API_KEY,
                org="portal-org",
                transport=httpx2.MockTransport(self.respond),
            )
        )
        self.sandboxes = SandboxesAPI(httpx_client=client)
        self.commands = CommandsAPI(httpx_client=client)
        self.snapshots = SnapshotsAPI(httpx_client=client)
        self.billing = BillingAPI(httpx_client=client)

    async def respond(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        await asyncio.sleep(0)
        if failure := self.next_failure:
            self.next_failure = None
            raise failure
        return self.replies.popleft()

    def check_request(
        self, method: str, *, path: str, params: dict[str, str] | None = None, body: dict[str, object] | None = None
    ) -> None:
        """Exactly one request was sent since the last check, and this is all of it."""
        self.assertEqual(len(self.requests), 1)
        sent = self.requests.pop()
        self.assertEqual((sent.method, sent.url.path), (method, f"/api/v1{path}"))
        self.assertEqual(dict(sent.url.params), params or {})
        self.assertEqual(sent.headers["Authorization"], f"Bearer {API_KEY.get_secret_value()}")
        self.assertEqual(sent.headers["X-Boat-Org"], "portal-org")
        self.assertEqual(sent.headers["Accept"], "application/json")
        if body is None:
            self.assertEqual(sent.content, b"")
        else:
            self.assertEqual(sent.headers["Content-Type"], "application/json")
            self.assertEqual(JSON_OBJECT.validate_json(sent.content), body)

    async def test_create_sandbox_wire_payload_and_no_post_retry(self) -> None:
        self.replies.append(
            httpx2.Response(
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
            httpx2.Response(
                503,
                json={"ok": False, "status": 503, "code": "no_ready_machine", "message": "try again"},
            )
        )
        with self.assertRaises(httpx2.HTTPStatusError) as error:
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
                httpx2.Response(200, json={"ok": True, "sandbox": sandbox_payload(ttlSeconds=None)}),
                httpx2.Response(200, json={"ok": True, "sandbox": sandbox_payload(ttlSeconds=7200)}),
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
                httpx2.Response(503),
                httpx2.Response(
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
        self.assertIsNotNone(operation)
        if operation is not None:
            self.assertEqual(operation.status, DeletionStatus.PROCESSING)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.requests[0].headers["X-Ascii-Confirm-Delete"], SANDBOX_ID)

    async def test_get_retries_transient_errors_and_not_400(self) -> None:
        self.next_failure = httpx2.ConnectError("reset")
        self.replies.extend(
            [
                httpx2.Response(502),
                httpx2.Response(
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
        self.replies.append(httpx2.Response(404, json={"ok": False, "code": "not_found", "message": "gone"}))
        with self.assertRaises(httpx2.HTTPStatusError):
            await self.sandboxes.fetch_sandbox(sandbox_id="bx_missing1")
        self.assertEqual(len(self.requests), 1)

    async def test_commands_snapshots_and_billing_endpoints(self) -> None:
        self.replies.extend(
            [
                httpx2.Response(
                    200,
                    json={"ok": True, "success": True, "commandId": "cmd_1", "exitCode": 0, "stdout": "ok\n"},
                ),
                httpx2.Response(
                    202,
                    json={
                        "ok": True,
                        "status": "saving",
                        "snapshot": {"name": "rift-cpu-v1", "status": "saving", "type": "default"},
                    },
                ),
                httpx2.Response(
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
                httpx2.Response(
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
                httpx2.Response(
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
        self.assertEqual((command.stdout, command.stderr), ("ok\n", ""))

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

    async def test_stop_sandbox(self) -> None:
        reply = {"ok": True, "id": SANDBOX_ID, "status": "archiving", "sandbox": sandbox_payload(state="archiving")}
        self.replies.extend(
            [httpx2.Response(202, json=reply), httpx2.Response(200, json={**reply, "forced": True, "sandbox": None})]
        )
        stopping = await self.sandboxes.stop_sandbox(sandbox_id=SANDBOX_ID)
        self.check_request("POST", path=f"/sandboxes/{SANDBOX_ID}/stop", body={})
        self.assertEqual((stopping.id, stopping.status), (SANDBOX_ID, "archiving"))
        self.assertEqual(stopping.sandbox.state if stopping.sandbox else None, SandboxState.ARCHIVING)

        forced = await self.sandboxes.stop_sandbox(
            sandbox_id=SANDBOX_ID, body=StopSandboxBody(force=True, exact=False, require_disk_retention=True)
        )
        self.check_request(
            "POST",
            path=f"/sandboxes/{SANDBOX_ID}/stop",
            body={"force": True, "exact": False, "requireDiskRetention": True},
        )
        self.assertTrue(forced.forced)
        self.assertIsNone(forced.sandbox)

    async def test_resume_sandbox(self) -> None:
        reply = {"ok": True, "id": SANDBOX_ID, "status": "resuming", "sandbox": sandbox_payload(state="provisioning")}
        self.replies.extend([httpx2.Response(202, json=reply), httpx2.Response(202, json=reply)])
        resuming = await self.sandboxes.resume_sandbox(sandbox_id=SANDBOX_ID)
        self.check_request("POST", path=f"/sandboxes/{SANDBOX_ID}/resume", body={})
        self.assertEqual((resuming.id, resuming.status), (SANDBOX_ID, "resuming"))
        self.assertEqual(resuming.sandbox.state if resuming.sandbox else None, SandboxState.PROVISIONING)

        await self.sandboxes.resume_sandbox(
            sandbox_id=SANDBOX_ID,
            body=ResumeSandboxBody(fail_fast=True, type=SandboxType.LARGE, no_env=True, ttl_seconds=None),
        )
        self.check_request(
            "POST",
            path=f"/sandboxes/{SANDBOX_ID}/resume",
            body={"failFast": True, "type": "large", "noEnv": True, "ttlSeconds": None},
        )

    async def test_recover_sandbox(self) -> None:
        self.replies.append(
            httpx2.Response(200, json={"ok": True, "status": "recovering", "message": "Restarting the boat agent."})
        )
        reply = await self.sandboxes.recover_sandbox(sandbox_id=SANDBOX_ID)
        self.check_request("POST", path=f"/sandboxes/{SANDBOX_ID}/recover")
        self.assertEqual((reply.status, reply.message), ("recovering", "Restarting the boat agent."))

    async def test_fetch_deletion_operation(self) -> None:
        self.replies.append(
            httpx2.Response(
                200,
                json={
                    "ok": True,
                    "operation": {
                        "id": "bdop_1",
                        "kind": "sandbox",
                        "targetId": SANDBOX_ID,
                        "reason": "explicit",
                        "status": "completed",
                        "stage": "completed",
                        "attemptCount": 1,
                        "requestedAt": "2026-12-23T00:00:00Z",
                        "completedAt": "2026-12-23T00:05:00Z",
                    },
                },
            )
        )
        operation = await self.sandboxes.fetch_deletion_operation(operation_id="bdop_1")
        self.check_request("GET", path="/deletion-operations/bdop_1")
        self.assertEqual((operation.id, operation.target_id), ("bdop_1", SANDBOX_ID))
        self.assertEqual(operation.status, DeletionStatus.COMPLETED)
        self.assertEqual(operation.completed_at, datetime(2026, 12, 23, 0, 5, tzinfo=UTC))

    async def test_fetch_and_update_network_policy(self) -> None:
        network = {"mode": "allow", "allow": ["github.com"], "inbound": "boat-only", "status": "enforced"}
        self.replies.extend(
            [
                httpx2.Response(200, json={"ok": True, "network": {**network, "inboundAllow": ["192.0.2.7"]}}),
                httpx2.Response(202, json={"ok": True, "network": {**network, "status": "pending"}}),
            ]
        )
        fetched = await self.sandboxes.fetch_network_policy(sandbox_id=SANDBOX_ID, include="inboundAllow")
        self.check_request("GET", path=f"/sandboxes/{SANDBOX_ID}/network", params={"include": "inboundAllow"})
        self.assertEqual((fetched.mode, fetched.allow), (NetworkMode.ALLOW, ["github.com"]))
        self.assertEqual((fetched.inbound, fetched.inbound_allow), (InboundPolicy.BOAT_ONLY, ["192.0.2.7"]))

        updated = await self.sandboxes.update_network_policy(
            sandbox_id=SANDBOX_ID,
            body=NetworkPolicyBody(
                mode=NetworkMode.ALLOW,
                allow=["github.com"],
                inbound=InboundPolicy.BOAT_ONLY,
                inbound_allow_add=["192.0.2.8"],
            ),
            include="access",
        )
        self.check_request(
            "PUT",
            path=f"/sandboxes/{SANDBOX_ID}/network",
            params={"include": "access"},
            body={
                "mode": "allow",
                "allow": ["github.com"],
                "inbound": "boat-only",
                "inboundAllowAdd": ["192.0.2.8"],
            },
        )
        self.assertEqual(updated.status, "pending")

    async def test_list_and_delete_saved_snapshots(self) -> None:
        self.replies.extend(
            [
                httpx2.Response(
                    200,
                    json={
                        "ok": True,
                        "snapshots": [{"name": "rift-cpu-v1", "status": "ready", "sizeBytes": 1024, "starts": 3}],
                        "allowance": {"org": None, "included": 10, "used": 1, "extra": 0, "extraDailyDollars": 0.0448},
                    },
                ),
                httpx2.Response(200, json={"ok": True, "name": "rift-cpu-v1", "status": "deleted"}),
            ]
        )
        saved = await self.snapshots.list_saved_snapshots(name_prefix="rift-", include="starts")
        self.check_request("GET", path="/saved-snapshots", params={"namePrefix": "rift-", "include": "starts"})
        self.assertEqual([snapshot.name for snapshot in saved.snapshots], ["rift-cpu-v1"])
        self.assertEqual((saved.snapshots[0].size_bytes, saved.snapshots[0].starts), (1024, 3))
        self.assertIsNotNone(saved.allowance)
        if saved.allowance is not None:
            self.assertEqual((saved.allowance.included, saved.allowance.used), (10, 1))
            self.assertEqual(saved.allowance.extra_daily_dollars, Decimal("0.0448"))

        deleted = await self.snapshots.delete_saved_snapshot(name="rift-cpu-v1")
        self.check_request("DELETE", path="/saved-snapshots/rift-cpu-v1")
        self.assertEqual((deleted.name, deleted.status), ("rift-cpu-v1", "deleted"))

    async def test_fetch_usage_by_label(self) -> None:
        self.replies.append(
            httpx2.Response(
                200,
                json={
                    "ok": True,
                    "groupBy": "label:lane",
                    "since": "2026-12-01T00:00:00Z",
                    "until": "2026-12-06T12:00:00Z",
                    "secondsPerDollar": 100000,
                    "groups": [
                        {"value": "rift-cpu", "sandboxes": 120, "seconds": 691200, "dollars": 6.912, "hours": 192},
                        {"value": None, "sandboxes": 2, "seconds": 7200, "dollars": 0.072, "hours": 2},
                    ],
                    "total": {"sandboxes": 122, "seconds": 698400, "dollars": 6.984, "hours": 194},
                    "hasMore": False,
                },
            )
        )
        usage = await self.billing.fetch_usage_by_label(group_by="label:lane", since="2026-12-01T00:00:00Z")
        self.check_request("GET", path="/usage", params={"groupBy": "label:lane", "since": "2026-12-01T00:00:00Z"})
        self.assertEqual([group.value for group in usage.groups], ["rift-cpu", None])
        self.assertEqual(usage.groups[0].dollars, Decimal("6.912"))
        self.assertEqual((usage.total.sandboxes, usage.total.dollars), (122, Decimal("6.984")))

    async def test_fetch_sandbox_costs(self) -> None:
        self.replies.append(
            httpx2.Response(
                200,
                json={
                    "ok": True,
                    "since": "2026-12-01T00:00:00Z",
                    "until": "2026-12-05T09:30:00Z",
                    "seconds": 2520000,
                    "dollars": 25.2,
                    "sandboxes": [
                        {
                            "id": SANDBOX_ID,
                            "state": "ready",
                            "cost": {"since": "2026-12-01T00:00:00Z", "seconds": 360000, "dollars": 3.6},
                        },
                    ],
                    "others": {"count": 0, "seconds": 0, "dollars": 0},
                    "deleted": {"count": 37, "seconds": 2160000, "dollars": 21.6},
                },
            )
        )
        costs = await self.billing.fetch_sandbox_costs(include="awakeSince")
        self.check_request("GET", path="/sandboxes/costs", params={"include": "awakeSince"})
        self.assertEqual((costs.dollars, costs.deleted.dollars), (Decimal("25.2"), Decimal("21.6")))
        self.assertEqual((costs.sandboxes[0].id, costs.others.count), (SANDBOX_ID, 0))
        self.assertIsNone(costs.sandboxes[0].name)
        self.assertEqual(costs.sandboxes[0].cost.dollars if costs.sandboxes[0].cost else None, Decimal("3.6"))

    async def test_responses_accept_unknown_values_while_requests_stay_strict(self) -> None:
        self.replies.extend(
            [
                httpx2.Response(
                    200,
                    json={
                        "ok": True,
                        "sandboxes": [
                            {
                                "id": "bx_future01",
                                "name": None,
                                "state": "migrating",
                                "type": "gpu-l4",
                                "vcpu": 0.5,
                                "memoryGB": 1.5,
                                "labels": None,
                                "ttlSeconds": "infinite",
                                "network": {
                                    "mode": "custom-egress",
                                    "allow": None,
                                    "inbound": "vpc-only",
                                    "inboundAllow": None,
                                    "httpsAllow": None,
                                    "updatedAt": "next-week",
                                },
                            },
                            {
                                "id": "bx_future02",
                                "state": "ready",
                                "labels": {"tier": "gold", "attempt": 2},
                            },
                        ],
                        "pageInfo": {"hasMore": False, "limit": 10},
                    },
                ),
                httpx2.Response(
                    200,
                    json={
                        "ok": True,
                        "snapshot": {"name": "future-snap", "status": "verifying", "type": "gpu-l4"},
                    },
                ),
                httpx2.Response(
                    200,
                    json={
                        "ok": True,
                        "canStart": True,
                        "machineTypes": [{"type": "gpu-l4", "available": True, "reason": None}],
                    },
                ),
                httpx2.Response(
                    200,
                    json={
                        "ok": True,
                        "sandboxId": "bx_future01",
                        "sandboxType": "gpu-l4",
                        "billingMultiplier": 4.5,
                        "since": "2026-12-23T00:00:00Z",
                        "until": "2026-12-23T01:00:00Z",
                        "seconds": 60,
                        "dollars": 0.01,
                        "secondsPerDollar": 6000,
                        "running": True,
                        "labels": None,
                    },
                ),
            ]
        )
        page = await self.sandboxes.list_sandboxes()
        first = page.sandboxes[0]
        self.assertIsNone(first.name)
        self.assertEqual(first.state, "migrating")
        self.assertEqual(first.type, "gpu-l4")
        self.assertEqual(first.memory_gb, Decimal("1.5"))
        self.assertEqual(first.vcpu, Decimal("0.5"))
        self.assertIsNone(first.labels)
        self.assertEqual(first.ttl_seconds, "infinite")
        self.assertIsNotNone(first.network)
        if first.network is not None:
            self.assertIsNone(first.network.allow)
            self.assertEqual(first.network.inbound, "vpc-only")
        self.assertEqual(page.sandboxes[1].labels, {"tier": "gold", "attempt": 2})

        snapshot = await self.snapshots.fetch_saved_snapshot(name="future-snap")
        self.assertEqual(snapshot.status, "verifying")
        self.assertEqual(snapshot.type, "gpu-l4")

        limits = await self.billing.fetch_limits()
        self.assertEqual(limits.machine_types[0].type, "gpu-l4")

        usage = await self.billing.fetch_sandbox_usage(sandbox_id="bx_future01")
        self.assertEqual(usage.sandbox_type, "gpu-l4")
        self.assertIsNone(usage.labels)

        with self.assertRaises(ValueError):
            CreateSandboxBody.model_validate({"type": "gpu-l4"})
        with self.assertRaises(ValueError):
            NetworkPolicyBody.model_validate({"inbound": "vpc-only"})

    def test_misspelled_request_field_raises(self) -> None:
        with self.assertRaisesRegex(ValueError, "ttl_secnds"):
            CreateSandboxBody.model_validate({"name": "web-1", "ttl_secnds": 600})
        with self.assertRaisesRegex(ValueError, "lable"):
            ListSandboxesQuery.model_validate({"lable": "lane=rift-cpu"})
        with self.assertRaisesRegex(ValueError, "timeout"):
            RunCommandBody.model_validate({"command": "true", "timeout": 10})

    async def test_delete_accepts_any_2xx_and_unknown_operation_values(self) -> None:
        self.replies.extend(
            [
                httpx2.Response(
                    202,
                    json={
                        "ok": True,
                        "operation": {
                            "id": "bdop_future",
                            "kind": "sandbox",
                            "targetId": SANDBOX_ID,
                            "status": "purging",
                            "stage": "draining_volumes",
                        },
                    },
                ),
                httpx2.Response(200, json={}),
                httpx2.Response(204, content=b""),
                httpx2.Response(202, json={"ok": True, "operation": "opaque"}),
            ]
        )
        operation = await self.sandboxes.delete_sandbox(sandbox_id=SANDBOX_ID)
        self.assertIsNotNone(operation)
        if operation is not None:
            self.assertEqual(operation.status, "purging")
            self.assertEqual(operation.stage, "draining_volumes")
        self.assertIsNone(await self.sandboxes.delete_sandbox(sandbox_id=SANDBOX_ID))
        self.assertIsNone(await self.sandboxes.delete_sandbox(sandbox_id=SANDBOX_ID))
        self.assertIsNone(await self.sandboxes.delete_sandbox(sandbox_id=SANDBOX_ID))

    async def test_errors_hold_neither_the_api_key_nor_the_command(self) -> None:
        body = RunCommandBody(command="export PASSWORD=never-on-an-error")
        for failure in (None, httpx2.ReadTimeout("no answer")):
            with self.subTest(failure=failure):
                self.next_failure = failure
                if failure is None:
                    self.replies.append(
                        httpx2.Response(
                            429,
                            json={"ok": False, "code": "rate_limited", "message": "slow down"},
                            headers={"Retry-After": "7"},
                        )
                    )
                with self.assertRaises(httpx2.HTTPError) as error:
                    await self.commands.run_command(sandbox_id=SANDBOX_ID, body=body)
                raised = error.exception
                self.assertEqual(raised.request.method, "POST")
                self.assertTrue(raised.request.url.path.endswith(f"/sandboxes/{SANDBOX_ID}/commands"))
                self.assertIn(API_KEY.get_secret_value(), self.requests[-1].headers["Authorization"])
                held = read_all_text(raised)
                self.assertNotIn(API_KEY.get_secret_value(), held)
                self.assertNotIn("never-on-an-error", held)
                match raised:
                    case httpx2.HTTPStatusError(response=response):
                        self.assertEqual(response.status_code, httpx2.codes.TOO_MANY_REQUESTS)
                        self.assertEqual(response.headers["Retry-After"], "7")
                        envelope = parse_error_envelope(response=response)
                        self.assertEqual(envelope.code if envelope else None, "rate_limited")
                    case _:
                        self.assertIs(type(raised), httpx2.ReadTimeout)
                        self.assertEqual(str(raised), "no answer")

    async def test_compressed_error_reply_stays_readable(self) -> None:
        self.replies.append(
            httpx2.Response(
                404,
                headers={"Content-Encoding": "gzip"},
                content=gzip.compress(b'{"ok": false, "code": "not_found", "message": "gone"}'),
            )
        )
        with self.assertRaises(httpx2.HTTPStatusError) as error:
            await self.sandboxes.fetch_sandbox(sandbox_id=SANDBOX_ID)
        envelope = parse_error_envelope(response=error.exception.response)
        self.assertEqual(envelope.code if envelope else None, "not_found")

    async def test_api_key_that_is_not_a_valid_header_is_not_printed(self) -> None:
        async with await asyncio.start_server(lambda _, writer: writer.close(), "127.0.0.1", 0) as server:
            host, port = server.sockets[0].getsockname()
            async with open_httpx_client(
                api_key=SecretStr("never-printed\n"), base_url=f"http://{host}:{port}"
            ) as httpx_client:
                with self.assertRaises(httpx2.LocalProtocolError) as error:
                    await BillingAPI(httpx_client=httpx_client).fetch_limits()
        self.assertNotIn("never-printed", read_all_text(error.exception))

    async def test_invalid_client_inputs_fail_before_io(self) -> None:
        with self.assertRaises(ValueError):
            open_httpx_client(api_key=SecretStr("   "))
        for timeout in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                open_httpx_client(api_key=API_KEY, timeout_seconds=timeout)
        with self.assertRaises(ValueError):
            open_httpx_client(api_key=API_KEY, retry_total=-1)
        self.assertIsNone(parse_error_envelope(response=httpx2.Response(502, content=b"bad gateway")))
        self.assertFalse(self.requests)


if __name__ == "__main__":
    unittest.main()
