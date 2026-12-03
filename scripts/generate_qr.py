"""Generate the registration QR code as a PNG file.

The QR code points to <PUBLIC_BASE_URL>/register (from .env / environment) unless --url is given.

Usage (from the project root):
    python scripts/generate_qr.py
    python scripts/generate_qr.py --url https://masalamarkt.de/register --out qr/shop-qr.png
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.qr import make_qr_png  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", help="URL to encode (default: PUBLIC_BASE_URL + /register)")
    parser.add_argument("--out", default="qr/masala-markt-whatsapp-qr.png", help="output PNG path")
    parser.add_argument("--box-size", type=int, default=20, help="pixels per QR module (default 20)")
    args = parser.parse_args()

    url = args.url or get_settings().registration_url
    if not url.startswith(("http://", "https://")):
        print("Error: URL must start with http:// or https://", file=sys.stderr)
        return 1

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(make_qr_png(url, box_size=args.box_size))
    print(f"QR code for {url}\nsaved to {out.resolve()}")
    if "localhost" in url or "127.0.0.1" in url:
        print("Warning: this URL only works on this computer. Set PUBLIC_BASE_URL to your real domain.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
