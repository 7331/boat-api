import asyncio
from pathlib import Path
from secrets import token_hex
import sys

import httpx
from pydantic import SecretStr
import structlog
import uvloop

from boat_api.billing.service import BillingAPI
from boat_api.client import open_httpx_client, parse_error_envelope
from boat_api.commands.models import RunCommandBody
from boat_api.commands.service import CommandsAPI
from boat_api.enums import InboundPolicy, SandboxType
from boat_api.sandboxes.models import CreateSandboxBody, ListSandboxesQuery, NetworkPolicyBody, UpdateSandboxBody
from boat_api.sandboxes.service import SandboxesAPI
from boat_api.snapshots.service import SnapshotsAPI

logger = structlog.get_logger(__name__)
READY_STATES = frozenset({"ready", "idle", "running"})


def read_api_key(*, path: Path) -> SecretStr:
    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.removeprefix("BOAT_API_KEY=").strip().strip("'\"")
        if value.startswith(("boat_", "box_")):
            return SecretStr(value)
    raise ValueError(f"No Boat API key found in {path}")


async def exercise_ephemeral_sandbox(
    *,
    sandboxes: SandboxesAPI,
    commands: CommandsAPI,
    billing: BillingAPI,
    ci: bool,
) -> None:
    label_value = f"smoke-{token_hex(4)}"
    created = await sandboxes.create_sandbox(
        body=CreateSandboxBody(
            type=SandboxType.DEFAULT,
            name=f"boat-api-{label_value}",
            labels={"purpose": label_value},
            ttl_seconds=600,
            no_env=True,
            snapshots=False,
            ci=ci,
            network=NetworkPolicyBody(inbound=InboundPolicy.BOAT_ONLY),
        ),
        idempotency_key=f"boat-api-{label_value}",
    )
    sandbox_id = created.sandbox.id
    logger.info("smoke_created", sandbox_id=sandbox_id, state=created.sandbox.state, ci=ci)
    try:
        listed = await sandboxes.list_sandboxes(query=ListSandboxesQuery(label=f"purpose={label_value}"))
        logger.info("smoke_label_filter", matched=len(listed.sandboxes), sandbox_id=sandbox_id)

        async with asyncio.timeout(90):
            while True:
                current = await sandboxes.fetch_sandbox(sandbox_id=sandbox_id)
                if current.state in READY_STATES:
                    break
                if current.state in {"error", "cancelled"}:
                    raise RuntimeError(f"Sandbox {sandbox_id} failed: {current.error or current.state}")
                await asyncio.sleep(2)

        updated = await sandboxes.update_sandbox(
            sandbox_id=sandbox_id,
            body=UpdateSandboxBody(ttl_seconds=900, extend_only=True),
        )
        network = await sandboxes.fetch_network_policy(sandbox_id=sandbox_id)
        command = await commands.run_command(
            sandbox_id=sandbox_id,
            body=RunCommandBody(command="uname -m && nproc && docker --version", timeout_seconds=15),
        )
        usage = await billing.fetch_sandbox_usage(sandbox_id=sandbox_id)
        logger.info(
            "smoke_verified",
            sandbox_id=sandbox_id,
            ttl_seconds=updated.ttl_seconds,
            inbound=network.inbound,
            exit_code=command.exit_code,
            output=command.output,
            seconds=usage.seconds,
            dollars=str(usage.dollars),
        )
    except httpx.HTTPStatusError as error:
        envelope = parse_error_envelope(response=error.response)
        logger.exception(
            "smoke_http_error",
            status=error.response.status_code,
            code=envelope.code if envelope else None,
            message=envelope.message if envelope else None,
            ci=ci,
        )
        raise
    finally:
        operation = await sandboxes.delete_sandbox(sandbox_id=sandbox_id)
        logger.info(
            "smoke_deleted",
            sandbox_id=sandbox_id,
            operation_id=operation.id if operation is not None else None,
            status=operation.status if operation is not None else None,
        )


async def main() -> None:
    args = sys.argv[1:]
    if not args:
        raise SystemExit("Usage: python -m e2e.live_smoke <boat_key_file> [--write] [--ci]")
    key_file = Path(args[0])
    write_mode = "--write" in args[1:]
    ci_mode = "--ci" in args[1:]
    api_key = read_api_key(path=key_file)

    async with open_httpx_client(api_key=api_key, timeout_seconds=30) as httpx_client:
        billing = BillingAPI(httpx_client=httpx_client)
        sandboxes = SandboxesAPI(httpx_client=httpx_client)
        snapshots = SnapshotsAPI(httpx_client=httpx_client)
        commands = CommandsAPI(httpx_client=httpx_client)

        limits = await billing.fetch_limits()
        page = await sandboxes.list_sandboxes(query=ListSandboxesQuery(limit=10))
        saved = await snapshots.list_saved_snapshots()
        costs = await billing.fetch_sandbox_costs()
        logger.info(
            "live_read_ok",
            plan=limits.sandbox_plan_key,
            can_start=limits.can_start,
            vm_hours_remaining=str(limits.plan_included.vm_hours_remaining) if limits.plan_included else None,
            active_sandboxes=len(page.sandboxes),
            saved_snapshots=len(saved.snapshots),
            month_dollars=str(costs.dollars),
        )
        if write_mode:
            await exercise_ephemeral_sandbox(
                sandboxes=sandboxes,
                commands=commands,
                billing=billing,
                ci=ci_mode,
            )


if __name__ == "__main__":
    uvloop.run(main())
