from datetime import datetime
from decimal import Decimal

from boat_api.enums import SandboxType, SavedSnapshotStatus
from boat_api.models import BoatModel


class SavedSnapshot(BoatModel):
    name: str
    status: SavedSnapshotStatus
    error: str | None = None
    source_sandbox_id: str | None = None
    snapshot_id: str | None = None
    type: SandboxType | None = None
    size_bytes: int | None = None
    created_at: datetime | None = None
    starts: int | None = None


class SavedSnapshotAllowance(BoatModel):
    org: str | None = None
    org_name: str | None = None
    included: int = 0
    used: int = 0
    extra: int = 0
    extra_monthly_dollars: Decimal = Decimal(0)
    extra_daily_dollars: Decimal = Decimal(0)


class SavedSnapshotListReply(BoatModel):
    snapshots: list[SavedSnapshot]
    allowance: SavedSnapshotAllowance | None = None


class SavedSnapshotReply(BoatModel):
    snapshot: SavedSnapshot
    status: str | None = None


class SaveSnapshotBody(BoatModel):
    sandbox_id: str
    name: str
    exact: bool | None = None


class DeleteSavedSnapshotReply(BoatModel):
    name: str
    status: str
