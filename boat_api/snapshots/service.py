import httpx2
import structlog

from boat_api.request_sender import RequestSender
from boat_api.snapshots.models import (
    DeleteSavedSnapshotReply,
    SavedSnapshot,
    SavedSnapshotListReply,
    SavedSnapshotReply,
    SaveSnapshotBody,
)

logger = structlog.get_logger(__name__)


class SnapshotsAPI:
    """Saves the disk of a sandbox under a name, to start new sandboxes from."""

    def __init__(self, *, httpx_client: httpx2.AsyncClient) -> None:
        self.httpx_client = httpx_client
        self.sender = RequestSender()

    async def list_saved_snapshots(
        self, *, name: str | None = None, name_prefix: str | None = None, include: str | None = None
    ) -> SavedSnapshotListReply:
        params = {
            key: value
            for key, value in (("name", name), ("namePrefix", name_prefix), ("include", include))
            if value is not None
        }
        http_response = await self.sender.send(self.httpx_client.get(url="/saved-snapshots", params=params or None))
        reply = SavedSnapshotListReply.model_validate_json(http_response.content)
        logger.debug("saved_snapshots_listed", count=len(reply.snapshots))
        return reply

    async def fetch_saved_snapshot(self, *, name: str, include: str | None = None) -> SavedSnapshot:
        params = {"include": include} if include is not None else None
        http_response = await self.sender.send(self.httpx_client.get(url=f"/saved-snapshots/{name}", params=params))
        snapshot = SavedSnapshotReply.model_validate_json(http_response.content).snapshot
        logger.debug("saved_snapshot_fetched", name=snapshot.name, status=snapshot.status)
        return snapshot

    async def save_snapshot(self, *, body: SaveSnapshotBody) -> SavedSnapshot:
        http_response = await self.sender.send(
            self.httpx_client.post(
                url="/saved-snapshots",
                json=body.model_dump(mode="json", by_alias=True, exclude_unset=True),
            )
        )
        snapshot = SavedSnapshotReply.model_validate_json(http_response.content).snapshot
        logger.info(
            "saved_snapshot_started",
            name=snapshot.name,
            sandbox_id=body.sandbox_id,
            status=snapshot.status,
        )
        return snapshot

    async def delete_saved_snapshot(self, *, name: str) -> DeleteSavedSnapshotReply:
        http_response = await self.sender.send(self.httpx_client.delete(url=f"/saved-snapshots/{name}"))
        reply = DeleteSavedSnapshotReply.model_validate_json(http_response.content)
        logger.info("saved_snapshot_deleted", name=reply.name, status=reply.status)
        return reply
