import re
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PlainSerializer, field_validator
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    """JSON uses camelCase (frontend/src/types/domain.ts); Python uses snake_case."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


def _iso_utc(value: datetime) -> str:
    # Same format as JavaScript's Date#toISOString, e.g. 2026-12-07T09:30:00.000Z
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# Every timestamp leaves the API in UTC, whatever the database session's time zone is.
UtcDateTime = Annotated[datetime, PlainSerializer(_iso_utc, return_type=str)]

# Optional output fields are left out of the JSON when empty (TypeScript `field?: T`).
OMIT_IF_NONE = {"default": None, "exclude_if": lambda v: v is None}


def _required(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("This field is required.")
    return value


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


RequiredText = Annotated[str, AfterValidator(_required)]
# "" and whitespace become None (cleared).
OptionalText = Annotated[str | None, AfterValidator(_optional_text)]


def _email(value: str | None) -> str | None:
    value = _optional_text(value)
    if value and not re.match(r"^\S+@\S+\.\S+$", value):
        raise ValueError("Enter a valid email.")
    return value


OptionalEmail = Annotated[str | None, AfterValidator(_email)]

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class DayHours(CamelModel):
    open: str
    close: str

    @field_validator("open", "close")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not HHMM.match(v):
            raise ValueError("Use 24-hour HH:MM times.")
        return v


def _week(value: list[DayHours | None]) -> list[DayHours | None]:
    if len(value) != 7:
        raise ValueError("Send one entry per weekday, Sunday first.")
    for day in value:
        if day and day.close <= day.open:
            raise ValueError("Closing time must be after opening time.")
    return value


# Index 0 is Sunday; None means closed / day off (frontend WeeklyHours).
WeeklyHours = Annotated[list[DayHours | None], AfterValidator(_week)]

Money = Annotated[float, Field(ge=0, le=9_999_999_999)]
