# Boat API

An async Python 3.14+ library for the [Boat Public API v1](https://docs.boat.dev/api/v1).

Use `uv add --editable ../boat-api/backend` from a neighboring Python project.

## Quickstart

```python
from boat_api.billing.service import BillingAPI
from boat_api.client import open_httpx_client
from boat_api.enums import InboundPolicy, SandboxType
from boat_api.sandboxes.models import CreateSandboxBody, NetworkPolicyBody
from boat_api.sandboxes.service import SandboxesAPI
from pydantic import SecretStr


async def launch_ephemeral_box(*, api_key: SecretStr, idempotency_key: str) -> str:
    async with open_httpx_client(api_key=api_key) as httpx_client:
        limits = await BillingAPI(httpx_client=httpx_client).fetch_limits()
        if not limits.can_start:
            raise RuntimeError(limits.start_blocked_reason or "cannot start sandbox")

        sandboxes = SandboxesAPI(httpx_client=httpx_client)
        created = await sandboxes.create_sandbox(
            body=CreateSandboxBody(
                type=SandboxType.DEFAULT,
                name="rift-cpu-01",
                labels={"lane": "rift-cpu"},
                ttl_seconds=21_600,
                no_env=True,
                snapshots=False,
                network=NetworkPolicyBody(inbound=InboundPolicy.BOAT_ONLY),
            ),
            idempotency_key=idempotency_key,
        )
        return created.sandbox.id
```

Open one HTTPX client for the lifetime of your application and pass it to the services you use.

| Service | Operations |
| --- | --- |
| [sandboxes](backend/boat_api/sandboxes/service.py) | List, fetch, create (with `Idempotency-Key`, labels, `snapshots=False`, `ci`, `from`, network policy), update (`extendOnly`, `ttlSeconds`), stop, resume, recover, delete (`X-Ascii-Confirm-Delete`), deletion operations, network policy |
| [commands](backend/boat_api/commands/service.py) | Run commands inside a sandbox |
| [snapshots](backend/boat_api/snapshots/service.py) | List, fetch, save (`exact=True`) and delete saved snapshots |
| [billing](backend/boat_api/billing/service.py) | Limits, per-sandbox usage, usage by label, monthly costs and sandbox CPU/RAM/IO metrics |

## Retries and errors

`open_httpx_client` retries transient `GET` and `DELETE` failures (HTTP 429 honoring `Retry-After`, and 5xx) with a bounded backoff. Non-idempotent `POST` and `PATCH` requests are never retried by the transport; pass `idempotency_key=` on `create_sandbox` when replaying an uncertain create.

All methods raise `httpx.HTTPStatusError` when Boat refuses a request and `httpx.RequestError` when the connection fails. `error.request` holds only the method and URL, never the API key or the request body. Use `parse_error_envelope(response=error.response)` to read Boat's structured error `code`, `message` and `request_id`.

## Development

```bash
uvx --from prek==0.6.2 prek run --stage pre-push --all-files
```
