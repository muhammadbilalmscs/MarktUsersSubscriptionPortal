"""Public customer pages and the public registration API."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.errors import ApiError, validation_fields
from app.schemas import RegistrationIn
from app.services import register_customer
from app.templating import templates

router = APIRouter()

DUPLICATE_MESSAGE = (
    "Good news – this WhatsApp number is already registered with Masala Markt, so there is "
    "no need to register again. If you have not been added to our WhatsApp offers group yet, "
    "we will add you within 1–2 days."
)
RATE_LIMIT_MESSAGE = "Too many attempts from your connection. Please wait a few minutes and try again."


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _rate_limit_ok(request: Request) -> bool:
    return request.app.state.register_limiter.hit(client_ip(request))


def registration_rate_limit(request: Request) -> None:
    if not _rate_limit_ok(request):
        limiter = request.app.state.register_limiter
        raise ApiError(
            429,
            "rate_limited",
            RATE_LIMIT_MESSAGE,
            headers={"Retry-After": str(limiter.retry_after(client_ip(request)))},
        )


# GET + HEAD so uptime monitors that use HEAD requests see the site as up.
@router.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse("/register", status_code=307)


@router.api_route("/register", methods=["GET", "HEAD"], response_class=HTMLResponse, include_in_schema=False)
def register_page(request: Request):
    return templates.TemplateResponse(request, "register.html", {"values": {}, "errors": {}})


@router.post("/register", response_class=HTMLResponse, include_in_schema=False)
def register_form(
    request: Request,
    full_name: str = Form(""),
    whatsapp_number: str = Form(""),
    privacy_consent: str = Form(""),
    db: Session = Depends(get_db),
):
    """Fallback for browsers without JavaScript: classic form POST + redirect."""
    values = {"full_name": full_name, "whatsapp_number": whatsapp_number}
    context = {"values": values, "errors": {}, "consent_checked": bool(privacy_consent)}

    if not _rate_limit_ok(request):
        context["form_error"] = RATE_LIMIT_MESSAGE
        return templates.TemplateResponse(request, "register.html", context, status_code=429)

    try:
        data = RegistrationIn(
            full_name=full_name,
            whatsapp_number=whatsapp_number,
            privacy_consent=privacy_consent in ("on", "true", "1", "yes"),
        )
    except ValidationError as exc:
        context["errors"] = validation_fields(exc.errors())
        context["form_error"] = "Please check the highlighted fields."
        return templates.TemplateResponse(request, "register.html", context, status_code=422)

    status, _ = register_customer(db, data, request.app.state.settings.default_phone_region)
    if status == "duplicate":
        context["form_info"] = DUPLICATE_MESSAGE
        return templates.TemplateResponse(request, "register.html", context, status_code=409)
    return RedirectResponse("/success", status_code=303)


@router.post(
    "/api/register",
    status_code=201,
    dependencies=[Depends(registration_rate_limit)],
    tags=["public"],
)
def api_register(payload: RegistrationIn, request: Request, db: Session = Depends(get_db)):
    status, _ = register_customer(db, payload, request.app.state.settings.default_phone_region)
    if status == "duplicate":
        raise ApiError(409, "already_registered", DUPLICATE_MESSAGE)
    # Deliberately no customer data in the response.
    return JSONResponse(
        {"status": "created", "message": "Registration received.", "redirect": "/success"},
        status_code=201,
    )


@router.get("/success", response_class=HTMLResponse, include_in_schema=False)
def success_page(request: Request):
    return templates.TemplateResponse(
        request, "success.html", {"back_url": request.app.state.settings.store_website_url}
    )


@router.get("/privacy", response_class=HTMLResponse, include_in_schema=False)
def privacy_page(request: Request):
    return templates.TemplateResponse(request, "privacy.html", {})


@router.api_route("/healthz", methods=["GET", "HEAD"], include_in_schema=False)
def healthz():
    return {"status": "ok"}


@router.get("/robots.txt", response_class=PlainTextResponse, include_in_schema=False)
def robots():
    return "User-agent: *\nDisallow: /admin\nDisallow: /api\n"
