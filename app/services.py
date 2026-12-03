"""Business logic shared by the HTML pages and the JSON API."""

import csv
import io
import math
import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import STATUS_ADDED, STATUS_PENDING, Customer, utcnow
from app.schemas import CustomerOut, RegistrationIn
from app.timeutil import (
    local_date,
    local_datetime,
    local_day_end_utc,
    local_day_start_utc,
    local_time,
    today_local,
)

PAGE_SIZE = 25


# --- registration ---------------------------------------------------------------------------


def register_customer(db: Session, data: RegistrationIn, default_region: str) -> tuple[str, Customer | None]:
    """Returns ("created", customer) or ("duplicate", existing_or_None)."""
    normalized = data.normalized_number(default_region)
    existing = db.scalar(select(Customer).where(Customer.whatsapp_number_normalized == normalized))
    if existing is not None:
        return "duplicate", existing

    now = utcnow()
    customer = Customer(
        full_name=data.full_name,
        whatsapp_number=data.whatsapp_number,
        whatsapp_number_normalized=normalized,
        privacy_consent=True,
        consent_timestamp=now,
        registration_timestamp=now,
        membership_status=STATUS_PENDING,
    )
    db.add(customer)
    try:
        db.commit()
    except IntegrityError:  # concurrent duplicate submission
        db.rollback()
        return "duplicate", None
    return "created", customer


# --- listing / filtering --------------------------------------------------------------------


def parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


@dataclass
class CustomerFilters:
    q: str = ""
    status: str = "all"  # all | pending | added
    date_from: date | None = None
    date_to: date | None = None
    sort: str = "newest"  # newest | oldest

    @classmethod
    def from_params(cls, q=None, status=None, date_from=None, date_to=None, sort=None) -> "CustomerFilters":
        status = status if status in ("pending", "added") else "all"
        sort = "oldest" if sort == "oldest" else "newest"
        return cls(
            q=(q or "").strip()[:100],
            status=status,
            date_from=parse_date(date_from),
            date_to=parse_date(date_to),
            sort=sort,
        )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _apply_filters(stmt: Select, f: CustomerFilters) -> Select:
    if f.q:
        pattern = f"%{_escape_like(f.q)}%"
        conditions = [
            Customer.full_name.ilike(pattern, escape="\\"),
            Customer.whatsapp_number.ilike(pattern, escape="\\"),
        ]
        digits = re.sub(r"\D", "", f.q)
        if len(digits) >= 3:
            conditions.append(Customer.whatsapp_number_normalized.like(f"%{digits}%"))
            if digits.startswith("0") and not digits.startswith("00") and len(digits) >= 4:
                # national format typed by the admin, e.g. "0176 ..." -> "+49176..."
                conditions.append(Customer.whatsapp_number_normalized.like(f"%{digits[1:]}%"))
        stmt = stmt.where(or_(*conditions))
    if f.status in (STATUS_PENDING, STATUS_ADDED):
        stmt = stmt.where(Customer.membership_status == f.status)
    if f.date_from:
        stmt = stmt.where(Customer.registration_timestamp >= local_day_start_utc(f.date_from))
    if f.date_to:
        stmt = stmt.where(Customer.registration_timestamp < local_day_end_utc(f.date_to))
    return stmt


@dataclass
class Page:
    items: list[Customer]
    total: int
    page: int
    page_size: int

    @property
    def pages(self) -> int:
        return max(1, math.ceil(self.total / self.page_size))

    @property
    def first_index(self) -> int:
        return 0 if self.total == 0 else (self.page - 1) * self.page_size + 1

    @property
    def last_index(self) -> int:
        return min(self.total, self.page * self.page_size)

    def window(self, radius: int = 2) -> list[int]:
        start = max(1, self.page - radius)
        end = min(self.pages, self.page + radius)
        return list(range(start, end + 1))


def query_customers(db: Session, f: CustomerFilters, page: int = 1, page_size: int = PAGE_SIZE) -> Page:
    total = db.scalar(_apply_filters(select(func.count(Customer.id)), f)) or 0
    pages = max(1, math.ceil(total / page_size))
    page = min(max(1, page), pages)
    order = (
        (Customer.registration_timestamp.asc(), Customer.id.asc())
        if f.sort == "oldest"
        else (Customer.registration_timestamp.desc(), Customer.id.desc())
    )
    stmt = _apply_filters(select(Customer), f).order_by(*order)
    items = list(db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)))
    return Page(items=items, total=total, page=page, page_size=page_size)


def latest_customers(db: Session, limit: int = 5) -> list[Customer]:
    stmt = select(Customer).order_by(Customer.registration_timestamp.desc(), Customer.id.desc())
    return list(db.scalars(stmt.limit(limit)))


def dashboard_stats(db: Session) -> dict[str, int]:
    def count(*where) -> int:
        return db.scalar(select(func.count(Customer.id)).where(*where)) or 0

    return {
        "total": count(),
        "today": count(Customer.registration_timestamp >= local_day_start_utc(today_local())),
        "pending": count(Customer.membership_status == STATUS_PENDING),
        "added": count(Customer.membership_status == STATUS_ADDED),
    }


# --- updates --------------------------------------------------------------------------------


def set_status(db: Session, customer: Customer, status: str) -> Customer:
    if status == STATUS_ADDED and customer.membership_status != STATUS_ADDED:
        customer.added_to_group_at = utcnow()
    elif status == STATUS_PENDING:
        customer.added_to_group_at = None
    customer.membership_status = status
    db.commit()
    return customer


def to_out(customer: Customer) -> CustomerOut:
    return CustomerOut(
        id=customer.id,
        full_name=customer.full_name,
        whatsapp_number=customer.whatsapp_number,
        whatsapp_number_normalized=customer.whatsapp_number_normalized,
        whatsapp_chat_url=customer.whatsapp_chat_url,
        privacy_consent=customer.privacy_consent,
        consent_timestamp=customer.consent_timestamp,
        registration_timestamp=customer.registration_timestamp,
        registration_date=local_date(customer.registration_timestamp),
        registration_time=local_time(customer.registration_timestamp),
        membership_status=customer.membership_status,
        membership_status_label=customer.status_label,
        added_to_group_at=customer.added_to_group_at,
        admin_notes=customer.admin_notes,
    )


# --- CSV export -----------------------------------------------------------------------------


def _csv_safe(value) -> str:
    """Prevent CSV/formula injection when the file is opened in Excel/LibreOffice."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def export_csv(db: Session) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "ID",
            "Full name",
            "WhatsApp number (as entered)",
            "WhatsApp number (normalized)",
            "Registration date (Berlin)",
            "Registration time (Berlin)",
            "Membership status",
            "Added to group at (Berlin)",
            "Privacy consent",
            "Consent timestamp (UTC)",
            "Admin notes",
        ]
    )
    stmt = select(Customer).order_by(Customer.registration_timestamp.desc(), Customer.id.desc())
    for c in db.scalars(stmt):
        writer.writerow(
            [
                c.id,
                _csv_safe(c.full_name),
                _csv_safe(c.whatsapp_number),
                _csv_safe(c.whatsapp_number_normalized),
                local_date(c.registration_timestamp),
                local_time(c.registration_timestamp),
                c.status_label,
                local_datetime(c.added_to_group_at),
                "yes" if c.privacy_consent else "no",
                c.consent_timestamp.isoformat() if c.consent_timestamp else "",
                _csv_safe(c.admin_notes),
            ]
        )
    # BOM so Excel opens UTF-8 names (umlauts, Urdu) correctly.
    return "﻿" + buf.getvalue()
