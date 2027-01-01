# Boat API

Use Python 3.14 or later. Read [ARCHITECTURE.md](ARCHITECTURE.md) before changing an interface.

This is a library. Keep the package markers empty and the endpoint groups one directory deep. A domain owns its `service.py` and `models.py`. Enums live in `boat_api/enums.py`. Keep the HTTPX2 factory and Bearer auth in `boat_api/client.py`. Applications construct the domain services directly. Applications own API key files, caches, spend caps, pooling, bootstrap scripts, persistence and structlog configuration.

Reuse one HTTPX2 client for the lifetime of the application. Each REST method makes one request through `RequestSender`, validates the response and logs success once. `RequestSender` raises the usual HTTPX2 exceptions without the request headers and body, so never call `raise_for_status()` or await the HTTPX2 client directly in a service. Retry only safe `GET` and `DELETE` requests on transient errors; callers supply `Idempotency-Key` when retrying creates. Never log API keys, bearer headers, or secret scripts.

`tests/` is offline and uses fake replies. `e2e/` calls the real API: never run it without the owner's permission, and `--write` creates a sandbox that costs money. A new method needs an offline test, a row in the README table and an example in `docs/responses.md`.

Run both from the repository root before finishing:

```bash
uvx --from prek==0.6.2 prek run --stage pre-push --all-files
uv run --python 3.15 --no-project python ~/.agents/skills/python-house-style/scripts/check.py . --full
```

The second is the owner's house style checker. It exists only on the owner's machine, so keep it out of the hooks: CI runs the same ones.
