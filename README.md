# Boat API

An async Python library for the [Boat Public API v1](https://docs.boat.dev/api/v1). Boat rents Ubuntu sandboxes by the second. With this library you create them, run commands in them, save snapshots and read what they cost.

- [What every method returns](docs/responses.md), with an example reply for each
- [How the code is built](ARCHITECTURE.md), and how to add an endpoint

## Install

Needs Python 3.14 or later.

```bash
uv add git+https://github.com/7331/boat-api --tag v0.2.0
```

It trusts the certificates of the system, so a bare container needs a package such as `ca-certificates`. Since 0.2.0 the library uses `httpx2`: catch `httpx2` errors and pass `httpx2` transports.

To work on both projects at once, use a neighboring checkout: `uv add --editable ../boat-api`.

## API key

Create a key in the Boat dashboard or with Boat's own command line, and keep it in `BOAT_API_KEY`:

```bash
boat api-key create my-project --preset ci --ttl 90d
export BOAT_API_KEY="boat_..."
```

A key with the `ci` preset can create sandboxes and delete the ones it created. Setting a network policy needs the `evals` or `admin` preset. See Boat's pages on [API keys](https://docs.boat.dev/api-keys) and [scopes](https://docs.boat.dev/api-keys/scopes.md). New keys start with `boat_`. Older ones start with `box_` and still work. The library never reads the environment or a file: your code passes the key in.

## Quickstart

A complete script. It creates a real sandbox, which costs money while it runs, and deletes it at the end.

```python
import asyncio
import os
from uuid import uuid4

from boat_api.client import open_httpx_client
from boat_api.commands.models import RunCommandBody
from boat_api.commands.service import CommandsAPI
from boat_api.enums import FAILED_STATES, READY_STATES, SandboxType
from boat_api.sandboxes.models import CreateSandboxBody, Sandbox
from boat_api.sandboxes.service import SandboxesAPI
from pydantic import SecretStr


async def wait_until_ready(sandboxes: SandboxesAPI, *, sandbox_id: str) -> Sandbox:
    async with asyncio.timeout(90):
        while (sandbox := await sandboxes.fetch_sandbox(sandbox_id=sandbox_id)).state not in READY_STATES:
            if sandbox.state in FAILED_STATES:
                raise RuntimeError(f"Sandbox {sandbox_id} failed: {sandbox.error or sandbox.state}")
            await asyncio.sleep(2)
    return sandbox


async def main() -> None:
    api_key = SecretStr(os.environ["BOAT_API_KEY"])
    async with open_httpx_client(api_key=api_key, timeout_seconds=60) as httpx_client:
        sandboxes = SandboxesAPI(httpx_client=httpx_client)
        commands = CommandsAPI(httpx_client=httpx_client)

        created = await sandboxes.create_sandbox(
            body=CreateSandboxBody(type=SandboxType.DEFAULT, name="my-first-sandbox", ttl_seconds=600),
            idempotency_key=str(uuid4()),
        )
        sandbox_id = created.sandbox.id
        try:
            sandbox = await wait_until_ready(sandboxes, sandbox_id=sandbox_id)
            print(sandbox.id, sandbox.state, sandbox.ip)

            result = await commands.run_command(sandbox_id=sandbox_id, body=RunCommandBody(command="uname -a"))
            print(result.exit_code, result.stdout)
        finally:
            await sandboxes.delete_sandbox(sandbox_id=sandbox_id)


asyncio.run(main())
```

Open one HTTPX2 client for the lifetime of your application and hand it to the services you use. To act for an organization, pass `org="..."` to `open_httpx_client`.

## Examples

Each function takes a service made as in the quickstart.

### Wait until a sandbox is ready

`create_sandbox` returns while the sandbox is still `provisioning`. Call `fetch_sandbox` until its state is in `READY_STATES`, as `wait_until_ready` does above. Stop when it is in `FAILED_STATES`.

`sandbox.state` is a plain string, so a state Boat adds later doesn't break your code.

### Run a command

```python
from boat_api.commands.models import RunCommandBody
from boat_api.commands.service import CommandsAPI


async def run_tests(commands: CommandsAPI, *, sandbox_id: str) -> str:
    result = await commands.run_command(
        sandbox_id=sandbox_id,
        body=RunCommandBody(command="npm test", cwd="app", env={"CI": "1"}, timeout_seconds=50),
    )
    if result.timed_out or result.exit_code != 0:
        raise RuntimeError(f"The tests failed: {result.stderr}")
    return result.stdout
```

A command that fails is a normal reply, not an exception. Boat stops a command after 30 seconds unless you set `timeout_seconds` (600 at most). The HTTP client gives up after 15 seconds unless you pass a longer `timeout_seconds` to `open_httpx_client`, so keep that one the longer of the two.

### Read every page

```python
from boat_api.sandboxes.models import ListSandboxesQuery, Sandbox
from boat_api.sandboxes.service import SandboxesAPI


async def list_all_sandboxes(sandboxes: SandboxesAPI) -> list[Sandbox]:
    found: list[Sandbox] = []
    cursor: str | None = None
    while True:
        page = await sandboxes.list_sandboxes(query=ListSandboxesQuery(limit=200, state="!archived", cursor=cursor))
        found += page.sandboxes
        cursor = page.page_info.next_cursor
        if not page.page_info.has_more or cursor is None:
            return found
```

### Save a snapshot

```python
import asyncio

from boat_api.enums import SavedSnapshotStatus
from boat_api.snapshots.models import SavedSnapshot, SaveSnapshotBody
from boat_api.snapshots.service import SnapshotsAPI


async def save_and_wait(snapshots: SnapshotsAPI, *, sandbox_id: str, name: str) -> SavedSnapshot:
    snapshot = await snapshots.save_snapshot(body=SaveSnapshotBody(sandbox_id=sandbox_id, name=name))
    async with asyncio.timeout(900):
        while snapshot.status == SavedSnapshotStatus.SAVING:
            await asyncio.sleep(5)
            snapshot = await snapshots.fetch_saved_snapshot(name=name)
    if snapshot.status != SavedSnapshotStatus.READY:
        raise RuntimeError(f"Snapshot {name} is {snapshot.status}: {snapshot.error}")
    return snapshot
```

Start a new sandbox from it with `CreateSandboxBody(from_snapshot=name)`. A sandbox created with `snapshots=False` can't be saved.

### Read costs

```python
from boat_api.billing.service import BillingAPI


async def print_costs(billing: BillingAPI) -> None:
    costs = await billing.fetch_sandbox_costs()
    print(f"${costs.dollars} this month, ${costs.deleted.dollars} of it on deleted sandboxes")
    for sandbox in costs.sandboxes:
        if sandbox.cost is not None:
            print(sandbox.id, sandbox.name, f"${sandbox.cost.dollars}")
```

Money is always a `Decimal`.

## Every method

The [example replies](docs/responses.md) show the fields. An optional field Boat left out is `None`. Fields in a reply that the library doesn't know are dropped, also when you asked for them with `include`. An unknown field in a body or query raises `pydantic.ValidationError` before anything is sent, so a misspelled `ttl_seconds` can't go unnoticed.

### [SandboxesAPI](boat_api/sandboxes/service.py)

| Method | What it does | Returns |
| --- | --- | --- |
| `list_sandboxes` | One page of sandboxes, with filters | `SandboxPage` |
| `fetch_sandbox` | One sandbox | `Sandbox` |
| `create_sandbox` | Starts a new sandbox | `CreateSandboxReply` |
| `update_sandbox` | Changes the name, labels, subdomain or time until it stops | `Sandbox` |
| `stop_sandbox` | Saves the disk and stops the billing | `SandboxActionReply` |
| `resume_sandbox` | Starts a stopped sandbox again | `SandboxActionReply` |
| `recover_sandbox` | Brings back a sandbox that stopped answering | `RecoverSandboxReply` |
| `delete_sandbox` | Deletes a sandbox and its snapshots for good | `DeletionOperation \| None` |
| `fetch_deletion_operation` | How far a deletion is | `DeletionOperation` |
| `fetch_network_policy` | Who can reach the sandbox, and what it can reach | `SandboxNetwork` |
| `update_network_policy` | Changes that | `SandboxNetwork` |

### [CommandsAPI](boat_api/commands/service.py)

| Method | What it does | Returns |
| --- | --- | --- |
| `run_command` | Runs a command and waits for it | `CommandResult` |

### [SnapshotsAPI](boat_api/snapshots/service.py)

| Method | What it does | Returns |
| --- | --- | --- |
| `list_saved_snapshots` | All saved snapshots and what the plan includes | `SavedSnapshotListReply` |
| `fetch_saved_snapshot` | One saved snapshot | `SavedSnapshot` |
| `save_snapshot` | Starts saving a sandbox under a name | `SavedSnapshot` |
| `delete_saved_snapshot` | Deletes a saved snapshot | `DeleteSavedSnapshotReply` |

### [BillingAPI](boat_api/billing/service.py)

| Method | What it does | Returns |
| --- | --- | --- |
| `fetch_limits` | Your plan, its limits and whether you can start a sandbox | `Limits` |
| `fetch_sandbox_usage` | Time and dollars of one sandbox | `SandboxUsage` |
| `fetch_usage_by_label` | Time and dollars per value of a label | `UsageByLabel` |
| `fetch_sandbox_costs` | What each sandbox cost this month | `SandboxCosts` |
| `fetch_sandbox_metrics` | CPU, memory, disk and IO over time | `SandboxMetrics` |

## Errors and retries

```python
from boat_api.client import parse_error_envelope
from boat_api.sandboxes.models import Sandbox
from boat_api.sandboxes.service import SandboxesAPI
import httpx2


async def find_sandbox(sandboxes: SandboxesAPI, *, sandbox_id: str) -> Sandbox | None:
    try:
        return await sandboxes.fetch_sandbox(sandbox_id=sandbox_id)
    except httpx2.HTTPStatusError as error:
        if (envelope := parse_error_envelope(response=error.response)) and envelope.code == "not_found":
            return None
        raise
```

| What happened | What you get |
| --- | --- |
| Boat answered with an error status | `httpx2.HTTPStatusError`. `parse_error_envelope` reads Boat's `code`, `message` and `request_id` from it, or returns `None` when the body isn't Boat's |
| No answer: a timeout or a lost connection | `httpx2.RequestError` |
| A success reply without a field the library needs | `pydantic.ValidationError` |

`error.request` holds only the method and URL. The API key and the request body are never on an error.

`GET` and `DELETE` are sent again after a 429, a 5xx, a timeout or a lost connection: 3 more times at most, with growing waits, or after the time in Boat's `Retry-After`. Change the number with `open_httpx_client(retry_total=...)`. Each retry logs the warning `stamina.retry_scheduled`.

`POST`, `PATCH` and `PUT` are never repeated for you. When you don't know whether a create arrived, call `create_sandbox` again with the same `idempotency_key` and the same body: Boat then returns the first sandbox instead of a second one.

## Development

Run every check, without network access to Boat:

```bash
uvx --from prek==0.6.2 prek run --stage pre-push --all-files
```

Run only the offline tests, which use fake replies:

```bash
uv run python -m unittest discover -s tests
```

### Live smoke test

This one calls the real API with your key. Without a flag it only reads: limits, sandboxes, saved snapshots and costs.

```bash
uv run python -m e2e.live_smoke path/to/boat.env
```

The key file holds one line, either the bare key or `BOAT_API_KEY=boat_...`. Keep it out of the repository. Flags go after the file:

| Flag | What it does |
| --- | --- |
| `--write` | **Creates a real sandbox, which costs money.** Waits until it is ready, runs a command, reads its usage and deletes it. If the script is killed, the sandbox stops by itself after about 15 minutes |
| `--ci` | Together with `--write`: makes it a CI sandbox, billed at Boat's CI rate. Does nothing alone |
