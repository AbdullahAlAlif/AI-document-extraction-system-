import re

from pydantic import BaseModel, EmailStr, field_validator


def normalize_bd_phone(raw: str) -> str | None:
    digits = re.sub(r"\D", "", raw)
    for prefix in ("00880", "880", "0"):  # international, country code, local trunk zero
        if digits.startswith(prefix):
            digits = digits[len(prefix):]
            break
    return f"+880{digits}" if len(digits) == 10 else None


class Resume(BaseModel):
    name: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    education: list[str] = []
    skills: list[str] = []

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v):
        if v is None:
            return v
        phone = normalize_bd_phone(v)
        if not phone:
            raise ValueError("phone must be a Bangladesh number: +880 followed by 10 digits")
        return phone

class ExtractionResult(BaseModel):
    data: Resume
    missing_fields: list[str]
    tools_used: list[str]