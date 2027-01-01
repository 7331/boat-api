# How the Boat API library is built

The application opens one HTTPX2 client and makes only the services it needs. `httpx_client` is all a service asks for.

## Files

```
pyproject.toml              package, dependencies and the settings of every check
uv.lock                     locked dependency versions
README.md                   how to use the library
AGENTS.md                   rules for coding agents
docs/responses.md           an example reply for every method

boat_api/                   the library, and the only folder in the wheel
  client.py                 open_httpx_client (address, key, timeout, retries), parse_error_envelope
  retry_transport.py        sends a GET or DELETE again when Boat is busy or the connection is lost
  request_sender.py         waits for the reply and keeps the key and body off errors
  models.py                 BoatModel for replies, BoatRequest for bodies and queries, and what several files share
  enums.py                  known sandbox types, states, network modes and statuses
  py.typed                  tells type checkers that the package has types
  sandboxes/service.py      SandboxesAPI: create, find, change, stop and delete sandboxes
  sandboxes/models.py       their queries, bodies and replies
  commands/service.py       CommandsAPI: run a command
  commands/models.py        its body and result
  snapshots/service.py      SnapshotsAPI: save, find and delete saved snapshots
  snapshots/models.py       their bodies and replies
  billing/service.py        BillingAPI: limits, usage, costs and metrics
  billing/models.py         their replies

tests/test_services.py      offline: every endpoint, retries and errors, with fake replies
tests/test_retry_transport.py offline: how often a request is sent, and how long it waits in between
tests/test_documentation.py offline: the examples in docs/responses.md and the tables in README.md
tests/test_lint_rules.py    offline: Ruff and ty still catch known bad code
e2e/live_smoke.py           live: calls the real API, only when you run it by hand
```

## Import layers

A file may import from the layers below its own. The four domains never import each other. `lint-imports` checks this with the contracts in [pyproject.toml](pyproject.toml).

```mermaid
flowchart TD
    subgraph domains["Domains: independent of each other"]
        sandboxes
        commands
        snapshots
        billing
    end
    subgraph transport["Transport: independent of each other"]
        client["client.py"]
        request_sender["request_sender.py"]
    end
    retry_transport["retry_transport.py"]
    subgraph shared["Shared data: independent of each other"]
        models["models.py"]
        enums["enums.py"]
    end
    domains --> transport
    client --> retry_transport
    transport --> shared
    domains --> shared
```

A second contract keeps data apart from work: no `models.py` may import HTTPX2, Stamina, `client.py` or a `service.py`, not even through another file.

## One request

```mermaid
sequenceDiagram
    participant App as Application
    participant Service as Service method
    participant Sender as RequestSender
    participant Client as HTTPX2 client
    participant Boat
    App->>Service: fetch_sandbox(sandbox_id=...)
    Service->>Sender: send(httpx_client.get(...))
    Sender->>Client: await the call
    Note over Client: BoatAuthentication adds the API key
    loop GET and DELETE only, 3 retries at most
        Client->>Boat: request
        Boat-->>Client: reply, or no answer
        Note over Client: On 429, 5xx or no answer, wait and try again
    end
    alt Success
        Client-->>Sender: 2xx reply
        Sender-->>Service: reply
        Note over Service: Pydantic reads it, one log line
        Service-->>App: Sandbox
    else Boat answered with an error
        Client-->>Sender: 4xx or 5xx reply
        Note over Sender: Copy with only the method and URL as its request
        Sender-->>App: httpx2.HTTPStatusError
    else No answer
        Client-->>Sender: httpx2.RequestError
        Note over Sender: Same error type, without the key and body
        Sender-->>App: httpx2.RequestError
    end
```

## Transport

[client.py](boat_api/client.py) owns the HTTPS address, the timeout, the Bearer key (with `X-Boat-Org` when `org` is set) and how many retries. [retry_transport.py](boat_api/retry_transport.py) does them with Stamina. Only `GET` and `DELETE` are retried, on 429, 5xx, a timeout or a lost connection, and `Retry-After` is honored. `POST`, `PATCH` and `PUT` are never retried here. Callers pass `idempotency_key=` to `create_sandbox` when they repeat a create that may have arrived.

## Adding an endpoint

1. **Models.** Put the query, the JSON body and the reply in the domain's `models.py`. [BoatModel](boat_api/models.py) turns Python names into camelCase, freezes instances and ignores fields it doesn't know. Bodies and queries extend `BoatRequest` instead, which raises on an unknown field: a dropped `ttl_seconds` would leave a sandbox running and costing money. Write `Field(alias=...)` only where the wire name is a Python keyword (`from`) or isn't camelCase (`memoryGB`).
   - Bodies use the enums, so a wrong value fails before it is sent.
   - Replies read those values as `str`, so a new one from Boat doesn't break callers. A field Boat can leave out is `... | None = None`. Never fill in an empty string or zero.
2. **Service.** Make one HTTPX2 call in the domain's `service.py`, through `await self.sender.send(self.httpx_client.get(...))`. `RequestSender` keeps the key and the body off every error, so never call `raise_for_status()` or await the client yourself.
   - Send a body with `model_dump(mode="json", by_alias=True, exclude_unset=True)`. A caller can then send `null` on purpose (`ttl_seconds=None`), and what they didn't set stays out.
   - Read the reply with `model_validate_json(http_response.content)`. `delete_sandbox` is the exception: every 2xx counts as accepted, whatever the body is.
3. **Log** once after success, reads at `debug` and writes at `info`, with named fields such as `sandbox_id` and `state`. Never log API keys, headers, commands or setup scripts.
4. **Test** the method, path, query, headers, body and parsed reply in [test_services.py](tests/test_services.py).
5. **Document** it: a row in the README table and an example in [docs/responses.md](docs/responses.md). [test_documentation.py](tests/test_documentation.py) fails until both are there.

Application policy stays with the caller: setup scripts, spending limits, stopping idle sandboxes and remembering a create that has to be repeated.

## Checks

The [hooks](.pre-commit-config.yaml) and [CI](.github/workflows/ci.yml) run the same command:

```bash
uvx --from prek==0.6.2 prek run --stage pre-push --all-files
```

| Check | What it guards |
| --- | --- |
| Ruff | Formatting, lint rules and banned APIs |
| ty | Types |
| `tests/test_lint_rules.py` | That Ruff and ty still report known bad code |
| Import Linter | The layers above |
| Deptry | Declared dependencies match the imports |
| `unittest` | The offline tests, without network access |
