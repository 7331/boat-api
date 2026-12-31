from datetime import datetime
from decimal import Decimal

from pydantic import Field, JsonValue

from boat_api.models import BoatModel, SandboxSummary


class MachineTypeAvailability(BoatModel):
    type: str
    available: bool
    reason: str | None = None


class PlanIncluded(BoatModel):
    vm_hours: Decimal
    vm_hours_remaining: Decimal
    period_end: datetime | str | None = None


class Wallet(BoatModel):
    balance_dollars: Decimal


class OveragePrices(BoatModel):
    vm_hour_dollars: Decimal | None = None
    saved_snapshot_day_dollars: Decimal | None = None


class Limits(BoatModel):
    access_tier: str | None = None
    can_start: bool
    blocked_reason: str | None = None
    start_blocked_reason: str | None = None
    active_sandboxes: int | None = None
    max_active_sandboxes: int | None = None
    max_creation_requests_per_minute: int | None = None
    max_creation_requests_per_day: int | None = None
    sandbox_plan_key: str | None = None
    sandbox_plan_dollars: Decimal | None = None
    plan_included: PlanIncluded | None = None
    wallet: Wallet | None = None
    overage_prices: OveragePrices | None = None
    machine_types: list[MachineTypeAvailability] = Field(default_factory=list)
    last_24h_usage_seconds: int | None = Field(default=None, alias="last24hUsageSeconds")
    trial_compute_cap_seconds: int | None = None
    trial_compute_used_seconds: int | None = None
    unlimited: bool = False
    billing_status: str | None = None
    subscription_status: str | None = None


class SandboxUsage(BoatModel):
    sandbox_id: str
    sandbox_type: str
    billing_multiplier: Decimal
    since: datetime | str
    until: datetime | str
    seconds: int
    dollars: Decimal
    seconds_per_dollar: int
    running: bool
    labels: dict[str, JsonValue] | None = None
    deleted_at: datetime | str | None = None
    peak_memory_bytes: int | None = None
    peak_cpu: Decimal | None = None
    oom_kills: int | None = None


class UsageFigures(BoatModel):
    sandboxes: int
    seconds: int
    dollars: Decimal
    hours: Decimal


class UsageByLabelGroup(BoatModel):
    value: str | None = None
    sandboxes: int | None = None
    seconds: int | None = None
    dollars: Decimal | None = None
    hours: Decimal | None = None


class UsageByLabel(BoatModel):
    group_by: str
    since: datetime | str
    until: datetime | str
    seconds_per_dollar: int
    groups: list[UsageByLabelGroup]
    total: UsageFigures
    has_more: bool = False


class SandboxCostPart(BoatModel):
    count: int
    seconds: int
    dollars: Decimal


class SandboxCost(BoatModel):
    since: datetime | str
    seconds: int
    dollars: Decimal


class SandboxCostRow(SandboxSummary):
    cost: SandboxCost | None = None


class SandboxCosts(BoatModel):
    since: datetime | str
    until: datetime | str
    seconds: int
    dollars: Decimal
    sandboxes: list[SandboxCostRow]
    others: SandboxCostPart
    deleted: SandboxCostPart


class SandboxMetricPoint(BoatModel):
    ts: int
    cpu_pct: Decimal
    mem_pct: Decimal
    disk_pct: Decimal | None = None
    io_pct: Decimal | None = None
    mem_used_mb: int | None = Field(default=None, alias="memUsedMB")
    mem_total_mb: int | None = Field(default=None, alias="memTotalMB")
    disk_used_gb: Decimal | None = Field(default=None, alias="diskUsedGB")
    disk_total_gb: Decimal | None = Field(default=None, alias="diskTotalGB")


class SandboxMetrics(BoatModel):
    range: str
    series: list[SandboxMetricPoint] = Field(default_factory=list)
    current: SandboxMetricPoint | None = None
    deleted_at: datetime | str | None = None
