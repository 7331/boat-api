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


# constant: callers compare a sandbox's state with these while they wait
READY_STATES = frozenset({SandboxState.READY, SandboxState.IDLE, SandboxState.RUNNING})
# constant: callers stop waiting when a sandbox's state is one of these
FAILED_STATES = frozenset({SandboxState.ERROR, SandboxState.CANCELLED})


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


class SavedSnapshotStatus(StrEnum):
    SAVING = "saving"
    READY = "ready"
    FAILED = "failed"
