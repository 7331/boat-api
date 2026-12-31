from datetime import datetime
from decimal import Decimal

from boat_api.models import BoatModel, BoatRequest


class SavedSnapshot(BoatModel):
    name: str
    status: str
    error: str | None = None
    source_sandbox_id: str | None = None
    snapshot_id: str | None = None
    type: str | None = None
    size_bytes: int | None = None
    created_at: datetime | str | None = None
    starts: int | None = None


class SavedSnapshotAllowance(BoatModel):
    org: str | None = None
    org_name: str | None = None
    included: int | None = None
    used: int | None = None
    extra: int | None = None
    extra_monthly_dollars: Decimal | None = None
    extra_daily_dollars: Decimal | None = None


class SavedSnapshotListReply(BoatModel):
    snapshots: list[SavedSnapshot]
    allowance: SavedSnapshotAllowance | None = None


class SavedSnapshotReply(BoatModel):
    snapshot: SavedSnapshot
    status: str | None = None


class SaveSnapshotBody(BoatRequest):
    sandbox_id: str
    name: str
    exact: bool | None = None


class DeleteSavedSnapshotReply(BoatModel):
    name: str
    status: str
