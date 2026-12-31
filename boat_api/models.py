from pydantic import BaseModel, ConfigDict, alias_generators


class BoatModel(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        alias_generator=alias_generators.to_camel,
        validate_by_name=True,
        extra="ignore",
    )


class PageInfo(BoatModel):
    next_cursor: str | None = None
    has_more: bool = False
    limit: int | None = None


class SandboxSummary(BoatModel):
    id: str
    name: str | None = None
    state: str | None = None
    type: str | None = None


class ErrorEnvelope(BoatModel):
    ok: bool = False
    type: str | None = None
    status: int | None = None
    code: str | None = None
    message: str | None = None
    request_id: str | None = None
