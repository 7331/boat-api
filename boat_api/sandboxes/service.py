import httpx2
from pydantic import ValidationError
import structlog

from boat_api.request_sender import RequestSender
from boat_api.sandboxes.models import (
    CreateSandboxBody,
    CreateSandboxReply,
    DeletionOperation,
    DeletionOperationReply,
    ListSandboxesQuery,
    NetworkPolicyBody,
    NetworkPolicyReply,
    RecoverSandboxReply,
    ResumeSandboxBody,
    Sandbox,
    SandboxActionReply,
    SandboxInfoReply,
    SandboxNetwork,
    SandboxPage,
    StopSandboxBody,
    UpdateSandboxBody,
)

logger = structlog.get_logger(__name__)


class SandboxesAPI:
    """Creates, finds, changes, stops and deletes sandboxes."""

    def __init__(self, *, httpx_client: httpx2.AsyncClient) -> None:
        self.httpx_client = httpx_client
        self.sender = RequestSender()

    async def list_sandboxes(self, *, query: ListSandboxesQuery | None = None) -> SandboxPage:
        params = query.model_dump(mode="json", by_alias=True, exclude_none=True) if query is not None else None
        http_response = await self.sender.send(self.httpx_client.get(url="/sandboxes", params=params))
        page = SandboxPage.model_validate_json(http_response.content)
        logger.debug("sandboxes_listed", count=len(page.sandboxes), has_more=page.page_info.has_more)
        return page

    async def fetch_sandbox(self, *, sandbox_id: str, include: str | None = None) -> Sandbox:
        params = {"include": include} if include is not None else None
        http_response = await self.sender.send(self.httpx_client.get(url=f"/sandboxes/{sandbox_id}", params=params))
        sandbox = SandboxInfoReply.model_validate_json(http_response.content).sandbox
        logger.debug("sandbox_fetched", sandbox_id=sandbox.id, state=sandbox.state)
        return sandbox

    async def create_sandbox(
        self, *, body: CreateSandboxBody, idempotency_key: str | None = None
    ) -> CreateSandboxReply:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key is not None else None
        http_response = await self.sender.send(
            self.httpx_client.post(
                url="/sandboxes",
                json=body.model_dump(mode="json", by_alias=True, exclude_unset=True),
                headers=headers,
            )
        )
        reply = CreateSandboxReply.model_validate_json(http_response.content)
        logger.info(
            "sandbox_created",
            sandbox_id=reply.sandbox.id,
            state=reply.sandbox.state,
            sandbox_type=reply.sandbox.type,
        )
        return reply

    async def update_sandbox(self, *, sandbox_id: str, body: UpdateSandboxBody) -> Sandbox:
        http_response = await self.sender.send(
            self.httpx_client.patch(
                url=f"/sandboxes/{sandbox_id}",
                json=body.model_dump(mode="json", by_alias=True, exclude_unset=True),
            )
        )
        sandbox = SandboxInfoReply.model_validate_json(http_response.content).sandbox
        logger.info("sandbox_updated", sandbox_id=sandbox.id, state=sandbox.state)
        return sandbox

    async def stop_sandbox(self, *, sandbox_id: str, body: StopSandboxBody | None = None) -> SandboxActionReply:
        payload = body.model_dump(mode="json", by_alias=True, exclude_unset=True) if body is not None else {}
        http_response = await self.sender.send(
            self.httpx_client.post(url=f"/sandboxes/{sandbox_id}/stop", json=payload)
        )
        reply = SandboxActionReply.model_validate_json(http_response.content)
        logger.info("sandbox_stopped", sandbox_id=sandbox_id, status=reply.status)
        return reply

    async def resume_sandbox(self, *, sandbox_id: str, body: ResumeSandboxBody | None = None) -> SandboxActionReply:
        payload = body.model_dump(mode="json", by_alias=True, exclude_unset=True) if body is not None else {}
        http_response = await self.sender.send(
            self.httpx_client.post(url=f"/sandboxes/{sandbox_id}/resume", json=payload)
        )
        reply = SandboxActionReply.model_validate_json(http_response.content)
        logger.info("sandbox_resumed", sandbox_id=sandbox_id, status=reply.status)
        return reply

    async def recover_sandbox(self, *, sandbox_id: str) -> RecoverSandboxReply:
        http_response = await self.sender.send(self.httpx_client.post(url=f"/sandboxes/{sandbox_id}/recover"))
        reply = RecoverSandboxReply.model_validate_json(http_response.content)
        logger.info("sandbox_recovery_requested", sandbox_id=sandbox_id, status=reply.status)
        return reply

    async def delete_sandbox(self, *, sandbox_id: str) -> DeletionOperation | None:
        http_response = await self.sender.send(
            self.httpx_client.delete(
                url=f"/sandboxes/{sandbox_id}",
                headers={"X-Ascii-Confirm-Delete": sandbox_id},
            )
        )
        try:
            operation: DeletionOperation | None = DeletionOperationReply.model_validate_json(
                http_response.content
            ).operation
        except ValidationError:
            operation = None
        logger.info(
            "sandbox_deleted",
            sandbox_id=sandbox_id,
            operation_id=operation.id if operation is not None else None,
            status=operation.status if operation is not None else None,
        )
        return operation

    async def fetch_deletion_operation(self, *, operation_id: str) -> DeletionOperation:
        http_response = await self.sender.send(self.httpx_client.get(url=f"/deletion-operations/{operation_id}"))
        operation = DeletionOperationReply.model_validate_json(http_response.content).operation
        logger.debug("deletion_operation_fetched", operation_id=operation.id, status=operation.status)
        return operation

    async def fetch_network_policy(self, *, sandbox_id: str, include: str | None = None) -> SandboxNetwork:
        params = {"include": include} if include is not None else None
        http_response = await self.sender.send(
            self.httpx_client.get(url=f"/sandboxes/{sandbox_id}/network", params=params)
        )
        network = NetworkPolicyReply.model_validate_json(http_response.content).network
        logger.debug("sandbox_network_fetched", sandbox_id=sandbox_id, inbound=network.inbound, mode=network.mode)
        return network

    async def update_network_policy(
        self, *, sandbox_id: str, body: NetworkPolicyBody, include: str | None = None
    ) -> SandboxNetwork:
        params = {"include": include} if include is not None else None
        http_response = await self.sender.send(
            self.httpx_client.put(
                url=f"/sandboxes/{sandbox_id}/network",
                params=params,
                json=body.model_dump(mode="json", by_alias=True, exclude_unset=True),
            )
        )
        network = NetworkPolicyReply.model_validate_json(http_response.content).network
        logger.info("sandbox_network_updated", sandbox_id=sandbox_id, inbound=network.inbound, mode=network.mode)
        return network
