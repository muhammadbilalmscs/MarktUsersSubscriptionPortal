"""SQLAlchemy models. All timestamps are stored in UTC."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from app.database import Base

STATUS_PENDING = "pending"
STATUS_ADDED = "added"
STATUS_LABELS = {STATUS_PENDING: "Pending", STATUS_ADDED: "Added to WhatsApp Group"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Stores timezone-aware datetimes as naive UTC, returns them as aware UTC.

    SQLite has no timezone support, so this keeps storage consistent and makes sure
    the application always works with aware datetimes.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetimes are not allowed; use timezone-aware UTC values.")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint(
            f"membership_status IN ('{STATUS_PENDING}', '{STATUS_ADDED}')",
            name="ck_customers_membership_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    whatsapp_number: Mapped[str] = mapped_column(String(40), nullable=False)
    whatsapp_number_normalized: Mapped[str] = mapped_column(
        String(20), nullable=False, unique=True, index=True
    )
    privacy_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consent_timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    registration_timestamp: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utcnow, index=True
    )
    membership_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=STATUS_PENDING, index=True
    )
    added_to_group_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    admin_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.membership_status, self.membership_status)

    @property
    def whatsapp_chat_url(self) -> str:
        return "https://wa.me/" + self.whatsapp_number_normalized.lstrip("+")


class Admin(Base):
    __tablename__ = "admins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
