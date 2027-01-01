import httpx2
import structlog

from boat_api.commands.models import CommandResult, RunCommandBody
from boat_api.request_sender import RequestSender

logger = structlog.get_logger(__name__)


class CommandsAPI:
    """Runs commands inside a sandbox."""

    def __init__(self, *, httpx_client: httpx2.AsyncClient) -> None:
        self.httpx_client = httpx_client
        self.sender = RequestSender()

    async def run_command(self, *, sandbox_id: str, body: RunCommandBody) -> CommandResult:
        http_response = await self.sender.send(
            self.httpx_client.post(
                url=f"/sandboxes/{sandbox_id}/commands",
                json=body.model_dump(mode="json", by_alias=True, exclude_unset=True),
            )
        )
        result = CommandResult.model_validate_json(http_response.content)
        logger.info(
            "command_completed",
            sandbox_id=sandbox_id,
            command_id=result.command_id,
            exit_code=result.exit_code,
            timed_out=result.timed_out,
        )
        return result
