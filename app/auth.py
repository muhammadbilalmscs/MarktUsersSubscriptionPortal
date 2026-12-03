"""Admin authentication: bcrypt password hashing, signed session cookies and CSRF tokens."""

import hashlib
import hmac
import logging
import re
import secrets

import bcrypt
from fastapi import Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.database import get_db
from app.errors import ApiError
from app.models import Admin, utcnow

logger = logging.getLogger("masala_markt.auth")

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_BYTES = 72  # bcrypt limit
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password-for-timing", bcrypt.gensalt()).decode()


class NotAuthenticated(Exception):
    """Raised when an admin-only resource is requested without a valid session."""


# --- passwords -----------------------------------------------------------------------------


def validate_username(username: str) -> str:
    username = (username or "").strip()
    if not _USERNAME_RE.match(username):
        raise ValueError("Username must be 3-50 characters: letters, digits, '.', '_' or '-'.")
    return username


def validate_new_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_BYTES} bytes long.")


def hash_password(password: str) -> str:
    validate_new_password(password)
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    data = (password or "").encode("utf-8")
    if len(data) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(data, password_hash.encode("utf-8"))
    except ValueError:
        return False


def authenticate(db: Session, username: str, password: str) -> Admin | None:
    admin = db.scalar(select(Admin).where(Admin.username == (username or "").strip()))
    if admin is None:
        verify_password(password, _DUMMY_HASH)  # same timing for unknown users
        return None
    return admin if verify_password(password, admin.password_hash) else None


def create_or_update_admin(db: Session, username: str, password: str, *, allow_update: bool) -> Admin:
    username = validate_username(username)
    password_hash = hash_password(password)
    admin = db.scalar(select(Admin).where(Admin.username == username))
    if admin is not None:
        if not allow_update:
            raise ValueError(f"Admin '{username}' already exists. Use --reset to change the password.")
        admin.password_hash = password_hash
    else:
        admin = Admin(username=username, password_hash=password_hash, created_at=utcnow())
        db.add(admin)
    db.commit()
    return admin


def bootstrap_admin_from_env(session_factory: sessionmaker[Session], settings: Settings) -> None:
    """Create the first admin from ADMIN_USERNAME/ADMIN_PASSWORD if no admin exists yet."""
    with session_factory() as db:
        if db.scalar(select(func.count(Admin.id))):
            # ADMIN_PASSWORD only creates the FIRST admin. Warn loudly if someone edited it
            # later expecting it to change the password - it does not.
            if settings.admin_username and settings.admin_password:
                admin = db.scalar(select(Admin).where(Admin.username == settings.admin_username.strip()))
                if admin is None or not verify_password(settings.admin_password, admin.password_hash):
                    logger.warning(
                        "ADMIN_PASSWORD in the environment/.env is IGNORED because an admin already "
                        "exists (it only creates the first admin). To change the password run: "
                        "python scripts/create_admin.py --username %s --reset",
                        settings.admin_username,
                    )
            return
        if settings.admin_username and settings.admin_password:
            try:
                create_or_update_admin(
                    db, settings.admin_username, settings.admin_password, allow_update=False
                )
            except ValueError as exc:
                logger.error("Could not create initial admin from environment: %s", exc)
                return
            logger.warning(
                "Initial admin '%s' created from environment. Remove ADMIN_PASSWORD from your "
                "environment/.env now.",
                settings.admin_username,
            )
        else:
            logger.warning(
                "No admin account exists. Create one with: python scripts/create_admin.py"
            )


# --- sessions & CSRF ------------------------------------------------------------------------


def _fingerprint(admin: Admin) -> str:
    # Changing the password changes the hash, which invalidates existing sessions.
    return hashlib.sha256(admin.password_hash.encode()).hexdigest()[:20]


def login_session(request: Request, admin: Admin) -> None:
    request.session.clear()
    request.session.update(
        admin_id=admin.id, fp=_fingerprint(admin), csrf=secrets.token_urlsafe(32)
    )


def logout_session(request: Request) -> None:
    request.session.clear()


def get_csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


def csrf_valid(request: Request, token: str | None) -> bool:
    expected = request.session.get("csrf")
    return bool(expected and token and hmac.compare_digest(str(expected), str(token)))


def require_admin(request: Request, db: Session = Depends(get_db)) -> Admin:
    admin_id = request.session.get("admin_id")
    if not admin_id:
        raise NotAuthenticated()
    admin = db.get(Admin, admin_id)
    if admin is None or not hmac.compare_digest(
        str(request.session.get("fp", "")), _fingerprint(admin)
    ):
        request.session.clear()
        raise NotAuthenticated()
    return admin


def require_csrf_header(request: Request) -> None:
    if not csrf_valid(request, request.headers.get("X-CSRF-Token")):
        raise ApiError(403, "csrf_failed", "Your session has expired. Please reload the page.")
