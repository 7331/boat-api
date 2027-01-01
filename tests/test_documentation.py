from annotationlib import Format, get_annotations
from collections.abc import Mapping
from pathlib import Path
import re
from typing import override
import unittest
from unittest import mock

import httpx2
from pydantic import JsonValue, SecretStr, TypeAdapter

from boat_api.billing.models import Limits, SandboxCosts, SandboxMetrics, SandboxUsage, UsageByLabel
from boat_api.billing.service import BillingAPI
from boat_api.client import open_httpx_client, parse_error_envelope
from boat_api.commands.models import CommandResult, RunCommandBody
from boat_api.commands.service import CommandsAPI
from boat_api.models import BoatModel, ErrorEnvelope
from boat_api.sandboxes.models import (
    CreateSandboxBody,
    CreateSandboxReply,
    DeletionOperationReply,
    NetworkPolicyBody,
    NetworkPolicyReply,
    RecoverSandboxReply,
    SandboxActionReply,
    SandboxInfoReply,
    SandboxPage,
    UpdateSandboxBody,
)
from boat_api.sandboxes.service import SandboxesAPI
from boat_api.snapshots.models import (
    DeleteSavedSnapshotReply,
    SavedSnapshotListReply,
    SavedSnapshotReply,
    SaveSnapshotBody,
)
from boat_api.snapshots.service import SnapshotsAPI

ROOT = Path(__file__).parents[1]
JSON_OBJECT = TypeAdapter(dict[str, JsonValue])
EXAMPLE = re.compile(
    r"^### `(?P<method>\w+)`\n\n(?P<text>.*?returns `(?P<returns>[^`]+)`.*?)\n\n```json\n(?P<reply>.*?)\n```",
    re.MULTILINE | re.DOTALL,
)
TABLE_ROW = re.compile(r"^\| `(?P<method>\w+)` \| .+ \| `(?P<returns>.+)` \|$", re.MULTILINE)
SANDBOX = {"sandbox_id": "bx_23456789"}
SNAPSHOT = {"name": "web-base"}

# What every method reads the reply with, and the arguments it can't do without.
CALLS: dict[str, tuple[type[BoatModel], Mapping[str, str | BoatModel]]] = {
    "list_sandboxes": (SandboxPage, {}),
    "fetch_sandbox": (SandboxInfoReply, SANDBOX),
    "create_sandbox": (CreateSandboxReply, {"body": CreateSandboxBody()}),
    "update_sandbox": (SandboxInfoReply, {**SANDBOX, "body": UpdateSandboxBody()}),
    "stop_sandbox": (SandboxActionReply, SANDBOX),
    "resume_sandbox": (SandboxActionReply, SANDBOX),
    "recover_sandbox": (RecoverSandboxReply, SANDBOX),
    "delete_sandbox": (DeletionOperationReply, SANDBOX),
    "fetch_deletion_operation": (DeletionOperationReply, {"operation_id": "bdop_00000001"}),
    "fetch_network_policy": (NetworkPolicyReply, SANDBOX),
    "update_network_policy": (NetworkPolicyReply, {**SANDBOX, "body": NetworkPolicyBody()}),
    "run_command": (CommandResult, {**SANDBOX, "body": RunCommandBody(command="echo hello")}),
    "list_saved_snapshots": (SavedSnapshotListReply, {}),
    "fetch_saved_snapshot": (SavedSnapshotReply, SNAPSHOT),
    "save_snapshot": (SavedSnapshotReply, {"body": SaveSnapshotBody(sandbox_id="bx_23456789", name="web-base")}),
    "delete_saved_snapshot": (DeleteSavedSnapshotReply, SNAPSHOT),
    "fetch_limits": (Limits, {}),
    "fetch_sandbox_usage": (SandboxUsage, SANDBOX),
    "fetch_usage_by_label": (UsageByLabel, {"group_by": "label:team"}),
    "fetch_sandbox_costs": (SandboxCosts, {}),
    "fetch_sandbox_metrics": (SandboxMetrics, SANDBOX),
}


class Documentation(unittest.IsolatedAsyncioTestCase):
    @override
    def setUp(self) -> None:
        self.examples = {
            example["method"]: example for example in EXAMPLE.finditer((ROOT / "docs/responses.md").read_text())
        }
        self.methods = {
            name: (service, get_annotations(method, format=Format.STRING)["return"])
            for service in (SandboxesAPI, CommandsAPI, SnapshotsAPI, BillingAPI)
            for name, method in vars(service).items()
            if not name.startswith("__")
        }

    async def test_every_method_reads_its_example(self) -> None:
        self.assertEqual(self.examples.keys(), self.methods.keys() | {"parse_error_envelope"})
        for name, (service, returns) in self.methods.items():
            with self.subTest(method=name):
                example = self.examples[name]
                self.assertEqual(example["returns"], returns)
                respond = mock.Mock(return_value=httpx2.Response(200, content=example["reply"]))
                reply_model, arguments = CALLS[name]
                async with open_httpx_client(
                    api_key=SecretStr("boat_example"), transport=httpx2.MockTransport(respond)
                ) as httpx_client:
                    returned = await getattr(service(httpx_client=httpx_client), name)(**arguments)

                request = respond.call_args.args[0]
                path = request.url.path.removeprefix("/api/v1")
                for argument, value in arguments.items():
                    path = path.replace(str(value), f"{{{argument}}}")
                self.assertTrue(example["text"].startswith(f"`{request.method} {path}` returns "))

                # Without the two fields every reply has, the example holds nothing that the models drop.
                body = JSON_OBJECT.validate_json(example["reply"])
                del body["ok"]
                body.pop("type", None)
                reply = reply_model.model_validate_json(JSON_OBJECT.dump_json(body), extra="forbid")
                self.assertIn(returned, [reply, *dict(reply).values()])

    def test_error_example(self) -> None:
        reply = self.examples["parse_error_envelope"]["reply"]
        envelope = parse_error_envelope(response=httpx2.Response(404, content=reply))
        self.assertEqual(envelope, ErrorEnvelope.model_validate_json(reply, extra="forbid"))
        self.assertEqual(envelope.code if envelope else None, "not_found")

    def test_readme_lists_every_method(self) -> None:
        rows = {
            row["method"]: row["returns"].replace("\\|", "|")
            for row in TABLE_ROW.finditer((ROOT / "README.md").read_text())
        }
        self.assertEqual(rows, {name: returns for name, (_, returns) in self.methods.items()})


if __name__ == "__main__":
    unittest.main()
