import httpx2
import structlog

from boat_api.billing.models import Limits, SandboxCosts, SandboxMetrics, SandboxUsage, UsageByLabel
from boat_api.request_sender import RequestSender

logger = structlog.get_logger(__name__)


class BillingAPI:
    """Reads the plan's limits, and what sandboxes used and cost. It changes nothing."""

    def __init__(self, *, httpx_client: httpx2.AsyncClient) -> None:
        self.httpx_client = httpx_client
        self.sender = RequestSender()

    async def fetch_limits(self, *, include: str | None = None) -> Limits:
        params = {"include": include} if include is not None else None
        http_response = await self.sender.send(self.httpx_client.get(url="/limits", params=params))
        limits = Limits.model_validate_json(http_response.content)
        logger.debug("limits_fetched", plan=limits.sandbox_plan_key, can_start=limits.can_start)
        return limits

    async def fetch_sandbox_usage(
        self, *, sandbox_id: str, since: str | None = None, until: str | None = None, include: str | None = None
    ) -> SandboxUsage:
        params = {
            key: value for key, value in (("since", since), ("until", until), ("include", include)) if value is not None
        }
        http_response = await self.sender.send(
            self.httpx_client.get(url=f"/sandboxes/{sandbox_id}/usage", params=params or None)
        )
        usage = SandboxUsage.model_validate_json(http_response.content)
        logger.debug("sandbox_usage_fetched", sandbox_id=usage.sandbox_id, seconds=usage.seconds, dollars=usage.dollars)
        return usage

    async def fetch_usage_by_label(
        self, *, group_by: str, since: str | None = None, until: str | None = None
    ) -> UsageByLabel:
        params = {
            key: value
            for key, value in (("groupBy", group_by), ("since", since), ("until", until))
            if value is not None
        }
        http_response = await self.sender.send(self.httpx_client.get(url="/usage", params=params))
        usage = UsageByLabel.model_validate_json(http_response.content)
        logger.debug("usage_by_label_fetched", group_by=usage.group_by, dollars=usage.total.dollars)
        return usage

    async def fetch_sandbox_costs(self, *, include: str | None = None) -> SandboxCosts:
        params = {"include": include} if include is not None else None
        http_response = await self.sender.send(self.httpx_client.get(url="/sandboxes/costs", params=params))
        costs = SandboxCosts.model_validate_json(http_response.content)
        logger.debug("sandbox_costs_fetched", dollars=costs.dollars, seconds=costs.seconds)
        return costs

    async def fetch_sandbox_metrics(self, *, sandbox_id: str, window: str | None = None) -> SandboxMetrics:
        params = {"range": window} if window is not None else None
        http_response = await self.sender.send(
            self.httpx_client.get(url=f"/sandboxes/{sandbox_id}/metrics", params=params)
        )
        metrics = SandboxMetrics.model_validate_json(http_response.content)
        logger.debug("sandbox_metrics_fetched", sandbox_id=sandbox_id, points=len(metrics.series))
        return metrics
