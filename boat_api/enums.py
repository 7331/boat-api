from enum import StrEnum


class SandboxType(StrEnum):
    SMALL = "small"
    DEFAULT = "default"
    LARGE = "large"
    XLARGE = "xlarge"


class SandboxState(StrEnum):
    INIT = "init"
    PROVISIONING = "provisioning"
    PROVISIONED = "provisioned"
    CLONING = "cloning"
    READY = "ready"
    IDLE = "idle"
    RUNNING = "running"
    ARCHIVING = "archiving"
    ARCHIVED = "archived"
    ERROR = "error"
    CANCELLED = "cancelled"


class NetworkMode(StrEnum):
    OPEN = "open"
    DENY = "deny"
    ALLOW = "allow"


class InboundPolicy(StrEnum):
    OPEN = "open"
    BOAT_ONLY = "boat-only"


class DeletionStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    BLOCKED = "blocked"
    COMPLETED = "completed"


class DeletionStage(StrEnum):
    REMOVING = "removing"
    WAITING_FOR_UPLOADS = "waiting_for_uploads"
    RETRYING = "retrying"
    COMPLETED = "completed"


class SavedSnapshotStatus(StrEnum):
    SAVING = "saving"
    READY = "ready"
    FAILED = "failed"
