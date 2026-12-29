# Boat API design

The application opens one HTTPX client and constructs just the services it needs. Each service receives `httpx_client` as its only dependency: [SandboxesAPI](backend/boat_api/sandboxes/service.py), [CommandsAPI](backend/boat_api/commands/service.py), [SnapshotsAPI](backend/boat_api/snapshots/service.py) and [BillingAPI](backend/boat_api/billing/service.py).

## Adding an endpoint

1. Define the query, JSON body and reply in the domain's `models.py`. [BoatModel](backend/boat_api/models.py) maps Python names to camelCase, freezes instances and allows unknown wire fields. Add `Field(alias=...)` only where the wire name is a Python keyword or does not follow camelCase (such as `from`). Request bodies use strict enums; response models read enum-like wire values as `str` and keep pass-through fields optional or nullable so new server values do not break callers. Any `2xx` reply to `delete_sandbox` counts as accepted regardless of its body shape.
2. Make one HTTPX call in the domain's `service.py`. Serialize request bodies with `model_dump(mode="json", by_alias=True, exclude_unset=True)` so callers can explicitly send `null` (for example `ttl_seconds=None`) without emitting unset optional fields.
3. Send the request with `await self.sender.send(self.httpx_client.get(...))` and parse with `model_validate_json(http_response.content)`. Log reads at `debug` and writes at `info` through structlog using named fields such as `sandbox_id` and `state`. `RequestSender` raises HTTPX exceptions whose request holds only the method and URL, never the API key or body. The reply stays on the error, so callers can parse Boat's error payload with `parse_error_envelope(response=error.response)`. Exclude API keys, bearer headers and setup scripts from logs.
4. Keep application policy in the caller, including bootstrap scripts, spend gates, idle teardown and create-replay state.

## Transport

[client.py](backend/boat_api/client.py) owns the HTTPS base URL, HTTPX timeout, Bearer token auth (`X-Boat-Org` when set) and bounded retries for `GET` and `DELETE` (429 and 5xx, honoring `Retry-After`). Non-idempotent `POST` and `PATCH` requests are never retried by the transport; callers pass `idempotency_key=` on `create_sandbox` when replaying an uncertain create.

## Checks

The [repository hooks](.pre-commit-config.yaml) and [CI](.github/workflows/ci.yml) use the locked environment. The full command is `uvx --from prek==0.6.2 prek run --stage pre-push --all-files`.

Ruff checks imports, formatting, signatures and banned APIs. Strict ty checks types. Import Linter enforces domain independence. Deptry verifies dependencies. The offline HTTP tests in [offline_boat.py](e2e/offline_boat.py) exercise auth, retries, idempotency, delete confirmation headers, wire serialization and error envelopes without network access.
