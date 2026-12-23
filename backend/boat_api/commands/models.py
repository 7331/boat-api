from boat_api.models import BoatModel


class RunCommandBody(BoatModel):
    command: str
    cwd: str | None = None
    env: dict[str, str] | None = None
    stdin: str | None = None
    user: str | None = None
    timeout_seconds: int | None = None


class CommandResult(BoatModel):
    success: bool = False
    command_id: str | None = None
    exit_code: int | None = None
    signal: str | None = None
    oom_killed: bool = False
    stdout: str = ""
    stderr: str = ""
    stdout_truncated: bool = False
    stderr_truncated: bool = False
    timed_out: bool = False
    cwd: str | None = None

    @property
    def output(self) -> str:
        return f"{self.stdout}{self.stderr}".strip()
