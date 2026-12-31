from pydantic import BaseModel, ConfigDict, alias_generators


class BoatModel(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        alias_generator=alias_generators.to_camel,
        validate_by_name=True,
        extra="allow",
    )


class PageInfo(BoatModel):
    next_cursor: str | None = None
    has_more: bool = False
    limit: int | None = None


class ErrorEnvelope(BoatModel):
    ok: bool = False
    type: str | None = None
    status: int | None = None
    code: str | None = None
    message: str | None = None
    request_id: str | None = None
