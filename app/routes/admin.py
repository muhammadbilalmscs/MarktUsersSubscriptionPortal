"""Admin pages (login, dashboard, QR/poster) and the authenticated admin API."""

from datetime import datetime
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.auth import (
    authenticate,
    csrf_valid,
    get_csrf_token,
    login_session,
    logout_session,
    require_admin,
    require_csrf_header,
)
from app.database import get_db
from app.errors import ApiError
from app.models import Admin, Customer
from app.qr import make_qr_png
from app.routes.customer import client_ip
from app.schemas import CustomerOut, CustomerPage, NotesUpdate, StatusUpdate
from app.services import (
    PAGE_SIZE,
    CustomerFilters,
    dashboard_stats,
    export_csv,
    latest_customers,
    query_customers,
    set_status,
    to_out,
)
from app.templating import templates
from app.timeutil import DISPLAY_TZ

router = APIRouter()
NO_STORE = {"Cache-Control": "no-store"}


def _int(value: str | None, default: int = 1) -> int:
    try:
        return int(value) if value else default
    except ValueError:
        return default


def _login_page(request: Request, error: str | None = None, status_code: int = 200, username: str = ""):
    return templates.TemplateResponse(
        request,
        "admin_login.html",
        {"csrf_token": get_csrf_token(request), "error": error, "username": username},
        status_code=status_code,
        headers=NO_STORE,
    )


# --- login / logout -------------------------------------------------------------------------


@router.get("/admin", include_in_schema=False)
def admin_root():
    return RedirectResponse("/admin/dashboard", status_code=307)


@router.get("/admin/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(request: Request):
    if request.session.get("admin_id"):
        return RedirectResponse("/admin/dashboard", status_code=303)
    return _login_page(request)


@router.post("/admin/login", response_class=HTMLResponse, include_in_schema=False)
def login_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    limiter = request.app.state.login_limiter
    ip = client_ip(request)
    if limiter.is_blocked(ip):
        return _login_page(
            request, "Too many failed attempts. Please wait 15 minutes and try again.", 429, username
        )
    if not csrf_valid(request, csrf_token):
        return _login_page(request, "Your session expired. Please try again.", 403, username)

    admin = authenticate(db, username, password)
    if admin is None:
        limiter.hit(ip)
        return _login_page(request, "Incorrect username or password.", 401, username)

    limiter.reset(ip)
    login_session(request, admin)
    return RedirectResponse("/admin/dashboard", status_code=303)


@router.post("/admin/logout", include_in_schema=False)
def logout(request: Request, csrf_token: str = Form("")):
    if request.session.get("admin_id") and not csrf_valid(request, csrf_token):
        return RedirectResponse("/admin/dashboard", status_code=303)
    logout_session(request)
    return RedirectResponse("/admin/login", status_code=303)


# --- dashboard ------------------------------------------------------------------------------


@router.get("/admin/dashboard", response_class=HTMLResponse, include_in_schema=False)
def dashboard(
    request: Request,
    admin: Admin = Depends(require_admin),
    db: Session = Depends(get_db),
    q: str | None = None,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sort: str | None = None,
    page: str | None = None,
):
    filters = CustomerFilters.from_params(q, status, date_from, date_to, sort)
    result = query_customers(db, filters, _int(page), PAGE_SIZE)

    base_params = {k: v for k, v in request.query_params.items() if k != "page" and v}

    def page_url(number: int) -> str:
        return "?" + urlencode({**base_params, "page": number})

    filters_active = bool(filters.q or filters.status != "all" or filters.date_from or filters.date_to)
    return templates.TemplateResponse(
        request,
        "admin_dashboard.html",
        {
            "admin": admin,
            "csrf_token": get_csrf_token(request),
            "stats": dashboard_stats(db),
            "latest": latest_customers(db, 5),
            "result": result,
            "filters": filters,
            "filters_active": filters_active,
            "page_url": page_url,
            "now_local": datetime.now(DISPLAY_TZ),
        },
        headers=NO_STORE,
    )


@router.get("/admin/qr", response_class=HTMLResponse, include_in_schema=False)
def qr_page(request: Request, admin: Admin = Depends(require_admin)):
    return templates.TemplateResponse(
        request,
        "admin_qr.html",
        {
            "admin": admin,
            "csrf_token": get_csrf_token(request),
            "registration_url": request.app.state.settings.registration_url,
        },
        headers=NO_STORE,
    )


@router.get("/admin/qr.png", include_in_schema=False)
def qr_png(request: Request, download: bool = False, admin: Admin = Depends(require_admin)):
    png = make_qr_png(request.app.state.settings.registration_url)
    headers = dict(NO_STORE)
    if download:
        headers["Content-Disposition"] = 'attachment; filename="masala-markt-whatsapp-qr.png"'
    return Response(png, media_type="image/png", headers=headers)


@router.get("/admin/poster", response_class=HTMLResponse, include_in_schema=False)
def poster(request: Request, admin: Admin = Depends(require_admin)):
    return templates.TemplateResponse(
        request,
        "poster.html",
        {"registration_url": request.app.state.settings.registration_url},
        headers=NO_STORE,
    )


# --- admin JSON API -------------------------------------------------------------------------


def _get_customer(db: Session, customer_id: int) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise ApiError(404, "not_found", "Customer not found.")
    return customer


@router.get("/api/admin/customers", response_model=CustomerPage, tags=["admin"])
def api_list_customers(
    response: Response,
    admin: Admin = Depends(require_admin),
    db: Session = Depends(get_db),
    q: str | None = None,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sort: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(PAGE_SIZE, ge=1, le=100),
):
    response.headers["Cache-Control"] = "no-store"
    filters = CustomerFilters.from_params(q, status, date_from, date_to, sort)
    result = query_customers(db, filters, page, page_size)
    return CustomerPage(
        items=[to_out(c) for c in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        pages=result.pages,
    )


@router.patch(
    "/api/admin/customers/{customer_id}/status",
    response_model=CustomerOut,
    dependencies=[Depends(require_csrf_header)],
    tags=["admin"],
)
def api_update_status(
    customer_id: int,
    payload: StatusUpdate,
    admin: Admin = Depends(require_admin),
    db: Session = Depends(get_db),
):
    customer = _get_customer(db, customer_id)
    return to_out(set_status(db, customer, payload.status))


@router.patch(
    "/api/admin/customers/{customer_id}/notes",
    response_model=CustomerOut,
    dependencies=[Depends(require_csrf_header)],
    tags=["admin"],
)
def api_update_notes(
    customer_id: int,
    payload: NotesUpdate,
    admin: Admin = Depends(require_admin),
    db: Session = Depends(get_db),
):
    customer = _get_customer(db, customer_id)
    customer.admin_notes = payload.admin_notes
    db.commit()
    return to_out(customer)


@router.delete(
    "/api/admin/customers/{customer_id}",
    status_code=204,
    dependencies=[Depends(require_csrf_header)],
    tags=["admin"],
)
def api_delete_customer(
    customer_id: int,
    admin: Admin = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Permanently delete a customer (e.g. a GDPR erasure request)."""
    customer = _get_customer(db, customer_id)
    db.delete(customer)
    db.commit()
    return Response(status_code=204)


@router.get("/api/admin/export/csv", tags=["admin"])
def api_export_csv(admin: Admin = Depends(require_admin), db: Session = Depends(get_db)):
    stamp = datetime.now(DISPLAY_TZ).strftime("%Y-%m-%d_%H%M")
    return Response(
        export_csv(db),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="masala-markt-customers-{stamp}.csv"',
            "Cache-Control": "no-store",
        },
    )
