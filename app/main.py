"""FastAPI application factory.

Run locally:   uvicorn app.main:app --reload
"""

import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app import __version__
from app.auth import NotAuthenticated, bootstrap_admin_from_env
from app.config import Settings, get_settings
from app.database import init_db
from app.errors import ApiError, error_response, validation_fields
from app.ratelimit import RateLimiter
from app.routes import admin, customer
from app.templating import templates

BASE_DIR = Path(__file__).resolve().parent
logger = logging.getLogger("masala_markt")

CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "font-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; "
    "base-uri 'self'; object-src 'none'"
)
_STATUS_CODES = {
    400: "bad_request", 401: "not_authenticated", 403: "forbidden", 404: "not_found",
    405: "method_not_allowed", 409: "conflict", 413: "payload_too_large", 422: "validation_error",
    429: "rate_limited",
}


def _is_api(request: Request) -> bool:
    return request.url.path.startswith("/api/")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    secret_key = settings.secret_key
    if not secret_key:
        if settings.is_production:
            raise RuntimeError("SECRET_KEY must be set when APP_ENV=production.")
        secret_key = secrets.token_urlsafe(48)
        logger.warning("SECRET_KEY not set – using a temporary key (admin sessions reset on restart).")
    elif settings.is_production and len(secret_key) < 32:
        raise RuntimeError("SECRET_KEY must be at least 32 characters in production.")

    engine, session_factory = init_db(settings.database_url)
    bootstrap_admin_from_env(session_factory, settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        engine.dispose()

    app = FastAPI(
        title="Masala Markt Registration",
        version=__version__,
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.register_limiter = RateLimiter(settings.register_rate_limit, settings.register_rate_window_seconds)
    app.state.login_limiter = RateLimiter(settings.login_rate_limit, settings.login_rate_window_seconds)

    app.add_middleware(
        SessionMiddleware,
        secret_key=secret_key,
        session_cookie="mm_admin_session",
        max_age=settings.session_max_age_seconds,
        same_site="lax",
        https_only=settings.session_cookie_secure,
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.path.startswith(("/admin", "/api/admin")):
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        return response

    # --- error handling: JSON for /api, friendly HTML elsewhere ---------------------------

    @app.exception_handler(NotAuthenticated)
    async def _not_authenticated(request: Request, _exc: NotAuthenticated):
        if _is_api(request):
            return error_response(401, "not_authenticated", "Please log in as an administrator.")
        return RedirectResponse("/admin/login", status_code=303)

    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError):
        return error_response(exc.status_code, exc.code, exc.message, exc.fields, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError):
        return error_response(
            422, "validation_error", "Please check the highlighted fields.", validation_fields(exc.errors())
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        if _is_api(request):
            message = exc.detail if isinstance(exc.detail, str) else "Request failed."
            return error_response(
                exc.status_code, _STATUS_CODES.get(exc.status_code, "error"), message, headers=exc.headers
            )
        return templates.TemplateResponse(
            request, "error.html", {"status_code": exc.status_code}, status_code=exc.status_code
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s", request.url.path, exc_info=exc)
        if _is_api(request):
            return error_response(500, "server_error", "Something went wrong. Please try again.")
        return templates.TemplateResponse(request, "error.html", {"status_code": 500}, status_code=500)

    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    app.include_router(customer.router)
    app.include_router(admin.router)
    return app


app = create_app()
