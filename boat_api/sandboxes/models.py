from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BeforeValidator, Field, JsonValue

from boat_api.enums import InboundPolicy, NetworkMode, SandboxType
from boat_api.models import BoatModel, PageInfo


def _none_to_empty_str(value: object) -> object:
    return "" if value is None else value


LenientStr = Annotated[str, BeforeValidator(_none_to_empty_str)]


class NetworkPolicyBody(BoatModel):
    mode: NetworkMode | None = None
    allow: list[str] | None = None
    inbound: InboundPolicy | None = None
    inbound_allow: list[str] | None = None
    inbound_allow_add: list[str] | None = None
    https_allow: list[str] | None = None
    https_allow_add: list[str] | None = None


class SandboxNetwork(BoatModel):
    mode: str | None = None
    allow: list[str] | None = None
    status: str | None = None
    inbound: str | None = None
    inbound_allow: list[str] | None = None
    https_allow: list[str] | None = None
    pending_reason: str | None = None
    api_bound: bool | None = None
    source: str | None = None
    updated_at: datetime | str | None = None


class Sandbox(BoatModel):
    id: str
    name: LenientStr = ""
    state: LenientStr = ""
    type: str | None = None
    vcpu: Decimal | None = None
    memory_gb: Decimal | None = Field(default=None, alias="memoryGB")
    billing_multiplier: Decimal | None = None
    ip: str | None = None
    ipv6: str | None = None
    url: str | None = None
    error: str | None = None
    health: str | None = None
    health_reason: str | None = None
    health_code: str | None = None
    setup_status: str | None = None
    setup_error: str | None = None
    labels: dict[str, JsonValue] | None = None
    ttl_seconds: int | str | None = None
    snapshots: bool | None = None
    monitoring: bool | None = None
    network: SandboxNetwork | None = None
    created_at: datetime | str | None = None
    updated_at: datetime | str | None = None
    stopped_at: datetime | str | None = None
    archive_after: datetime | str | None = None


class ListSandboxesQuery(BoatModel):
    limit: int | None = None
    cursor: str | None = None
    state: str | None = None
    type: SandboxType | None = None
    name: str | None = None
    name_prefix: str | None = None
    label: str | None = None
    ci: bool | None = None
    snapshots: bool | None = None
    include: str | None = None


class SandboxPage(BoatModel):
    sandboxes: list[Sandbox]
    page_info: PageInfo = PageInfo()


class CreateSandboxBody(BoatModel):
    type: SandboxType | None = None
    name: str | None = None
    labels: dict[str, str] | None = None
    ttl_seconds: int | None = None
    no_env: bool | None = None
    snapshots: bool | None = None
    monitoring: bool | None = None
    network: NetworkPolicyBody | None = None
    fail_fast: bool | None = None
    from_snapshot: str | None = Field(default=None, alias="from")
    ci: bool | None = None
    setup_script: str | None = None
    env: dict[str, str] | None = None
    environment: str | None = None
    require_disk_retention: bool | None = None


class CreateSandboxReply(BoatModel):
    status: str | None = None
    ttl_seconds: int | None = None
    sandbox: Sandbox


class SandboxInfoReply(BoatModel):
    sandbox: Sandbox


class UpdateSandboxBody(BoatModel):
    name: str | None = None
    labels: dict[str, str] | None = None
    ttl_seconds: int | None = None
    extend_only: bool | None = None
    subdomain: str | None = None


class StopSandboxBody(BoatModel):
    require_disk_retention: bool | None = None
    force: bool | None = None
    exact: bool | None = None


class ResumeSandboxBody(BoatModel):
    fail_fast: bool | None = None
    type: SandboxType | None = None
    no_env: bool | None = None
    ttl_seconds: int | None = None


class SandboxActionReply(BoatModel):
    id: str | None = None
    status: LenientStr = ""
    sandbox: Sandbox | None = None
    forced: bool | None = None
    status_url: str | None = None


class RecoverSandboxReply(BoatModel):
    status: LenientStr = ""
    message: str | None = None


class DeletionOperation(BoatModel):
    id: str | None = None
    kind: str | None = None
    target_id: str | None = None
    reason: str | None = None
    status: str | None = None
    stage: str | None = None
    attempt_count: int | None = None
    requested_at: datetime | str | None = None
    expected_by: datetime | str | None = None
    completed_at: datetime | str | None = None


class DeletionOperationReply(BoatModel):
    operation: DeletionOperation


class NetworkPolicyReply(BoatModel):
    network: SandboxNetwork
