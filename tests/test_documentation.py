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


class Documentation(unittest.IsolatedAsyncioTestCase):
    @override
    def setUp(self) -> None:
        self.root = Path(__file__).parents[1]
        self.json_object = TypeAdapter(dict[str, JsonValue])
        example_pattern = re.compile(
            r"^### `(?P<method>\w+)`\n\n(?P<text>.*?returns `(?P<returns>[^`]+)`.*?)\n\n```json\n(?P<reply>.*?)\n```",
            re.MULTILINE | re.DOTALL,
        )
        self.examples = {
            example["method"]: example
            for example in example_pattern.finditer((self.root / "docs/responses.md").read_text())
        }
        sandbox = {"sandbox_id": "bx_23456789"}
        snapshot = {"name": "web-base"}
        # What every method reads the reply with, and the arguments it can't do without.
        self.calls: dict[str, tuple[type[BoatModel], Mapping[str, str | BoatModel]]] = {
            "list_sandboxes": (SandboxPage, {}),
            "fetch_sandbox": (SandboxInfoReply, sandbox),
            "create_sandbox": (CreateSandboxReply, {"body": CreateSandboxBody()}),
            "update_sandbox": (SandboxInfoReply, {**sandbox, "body": UpdateSandboxBody()}),
            "stop_sandbox": (SandboxActionReply, sandbox),
            "resume_sandbox": (SandboxActionReply, sandbox),
            "recover_sandbox": (RecoverSandboxReply, sandbox),
            "delete_sandbox": (DeletionOperationReply, sandbox),
            "fetch_deletion_operation": (DeletionOperationReply, {"operation_id": "bdop_00000001"}),
            "fetch_network_policy": (NetworkPolicyReply, sandbox),
            "update_network_policy": (NetworkPolicyReply, {**sandbox, "body": NetworkPolicyBody()}),
            "run_command": (CommandResult, {**sandbox, "body": RunCommandBody(command="echo hello")}),
            "list_saved_snapshots": (SavedSnapshotListReply, {}),
            "fetch_saved_snapshot": (SavedSnapshotReply, snapshot),
            "save_snapshot": (
                SavedSnapshotReply,
                {"body": SaveSnapshotBody(sandbox_id="bx_23456789", name="web-base")},
            ),
            "delete_saved_snapshot": (DeleteSavedSnapshotReply, snapshot),
            "fetch_limits": (Limits, {}),
            "fetch_sandbox_usage": (SandboxUsage, sandbox),
            "fetch_usage_by_label": (UsageByLabel, {"group_by": "label:team"}),
            "fetch_sandbox_costs": (SandboxCosts, {}),
            "fetch_sandbox_metrics": (SandboxMetrics, sandbox),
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
                reply_model, arguments = self.calls[name]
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
                body = self.json_object.validate_json(example["reply"])
                del body["ok"]
                body.pop("type", None)
                reply = reply_model.model_validate_json(self.json_object.dump_json(body), extra="forbid")
                self.assertIn(returned, [reply, *dict(reply).values()])

    def test_error_example(self) -> None:
        reply = self.examples["parse_error_envelope"]["reply"]
        envelope = parse_error_envelope(response=httpx2.Response(404, content=reply))
        self.assertEqual(envelope, ErrorEnvelope.model_validate_json(reply, extra="forbid"))
        self.assertEqual(envelope.code if envelope else None, "not_found")

    def test_readme_lists_every_method(self) -> None:
        rows = {
            row["method"]: row["returns"].replace("\\|", "|")
            for row in re.finditer(
                r"^\| `(?P<method>\w+)` \| .+ \| `(?P<returns>.+)` \|$",
                (self.root / "README.md").read_text(),
                re.MULTILINE,
            )
        }
        self.assertEqual(rows, {name: returns for name, (_, returns) in self.methods.items()})


if __name__ == "__main__":
    unittest.main()
