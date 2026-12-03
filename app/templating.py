"""Jinja2 templates with Berlin-time filters and shared business details."""

import hashlib
from pathlib import Path

from fastapi.templating import Jinja2Templates

from app import __version__
from app.phone import format_international
from app.timeutil import local_date, local_datetime, local_time

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"


def _asset_version() -> str:
    """Cache-busting token that changes whenever the CSS/JS files change."""
    digest = hashlib.sha256(__version__.encode())
    for path in sorted(STATIC_DIR.glob("**/*")):
        if path.suffix in (".css", ".js") and path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()[:10]

BUSINESS = {
    "name": "Masala Markt",
    "street": "Ollenhauerstraße 138",
    "city": "13403 Berlin",
    "country": "Germany",
    "address_line": "Ollenhauerstraße 138, 13403 Berlin, Germany",
}

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.globals.update(business=BUSINESS, asset_version=_asset_version())
templates.env.filters.update(
    berlin_date=local_date,
    berlin_time=local_time,
    berlin_datetime=local_datetime,
    phone_display=format_international,
)
