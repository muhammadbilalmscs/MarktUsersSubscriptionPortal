"""Pydantic request/response schemas."""

import re
import unicodedata
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.phone import normalize_phone

_NAME_PUNCTUATION = set(" .'-’")


def clean_name(value: str) -> str:
    name = re.sub(r"\s+", " ", (value or "").strip())
    if not name:
        raise ValueError("Please enter your full name.")
    if len(name) < 2:
        raise ValueError("Your name must be at least 2 characters long.")
    if len(name) > 100:
        raise ValueError("Your name must be at most 100 characters long.")
    for ch in name:
        if ch.isalpha() or ch in _NAME_PUNCTUATION or unicodedata.category(ch).startswith("M"):
            continue
        raise ValueError("Please use letters only in your name (spaces, - and ' are fine).")
    if not any(ch.isalpha() for ch in name):
        raise ValueError("Please enter your full name.")
    return name


class RegistrationIn(BaseModel):
    """Public registration. Defaults are empty so missing fields get friendly messages."""

    model_config = ConfigDict(str_max_length=200, validate_default=True)

    full_name: str = ""
    whatsapp_number: str = ""
    privacy_consent: bool = False

    # Filled in by the validator below; not accepted from the client.
    _normalized: str = ""

    @field_validator("full_name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return clean_name(value)

    @field_validator("whatsapp_number")
    @classmethod
    def _validate_number(cls, value: str) -> str:
        value = re.sub(r"\s+", " ", (value or "").strip())
        if not value:
            raise ValueError("Please enter your WhatsApp number.")
        normalize_phone(value)  # raises ValueError with a friendly message
        return value

    @field_validator("privacy_consent")
    @classmethod
    def _require_consent(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("Please tick the box to agree to be contacted via WhatsApp.")
        return value

    def normalized_number(self, default_region: str = "DE") -> str:
        return normalize_phone(self.whatsapp_number, default_region)


class StatusUpdate(BaseModel):
    status: Literal["pending", "added"]


class NotesUpdate(BaseModel):
    admin_notes: str | None = Field(default=None, max_length=1000)

    @field_validator("admin_notes")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class CustomerOut(BaseModel):
    id: int
    full_name: str
    whatsapp_number: str
    whatsapp_number_normalized: str
    whatsapp_chat_url: str
    privacy_consent: bool
    consent_timestamp: datetime | None
    registration_timestamp: datetime
    registration_date: str
    registration_time: str
    membership_status: str
    membership_status_label: str
    added_to_group_at: datetime | None
    admin_notes: str | None


class CustomerPage(BaseModel):
    items: list[CustomerOut]
    total: int
    page: int
    page_size: int
    pages: int
