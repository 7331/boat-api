# Boat API

Use Python 3.14 or later. Read [the design guide](ARCHITECTURE.md) before changing an interface.

This is a library. Keep the package markers empty and the endpoint groups one directory deep. A domain owns its `service.py`, `models.py` and any domain-specific `enums.py`. Keep the HTTPX factory and Bearer auth in `client.py`. Applications construct the domain services directly. Applications own API key files, caches, spend caps, pooling, bootstrap scripts, persistence and structlog configuration.

Reuse one HTTPX client for the lifetime of the application. Each REST method makes one request through `RequestSender`, validates the response and logs success once. `RequestSender` raises the usual HTTPX exceptions without the request headers and body, so never call `raise_for_status()` or await the HTTPX client directly in a service. Retry only safe `GET` and `DELETE` requests on transient errors; callers supply `Idempotency-Key` when retrying creates. Never log API keys, bearer headers, or secret scripts. Run checks without account access or real sandboxes.

Run `uvx --from prek==0.6.2 prek run --stage pre-push --all-files` from the repository root.
