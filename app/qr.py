"""QR code generation (PNG)."""

import io
from functools import lru_cache

import qrcode
from qrcode.constants import ERROR_CORRECT_Q


@lru_cache(maxsize=8)
def make_qr_png(data: str, box_size: int = 20, border: int = 4) -> bytes:
    """Black-on-white QR with a full quiet zone and 25% error correction.

    These settings scan reliably with standard iPhone/Android cameras, also when printed
    and slightly damaged or photographed at an angle.
    """
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_Q, box_size=box_size, border=border)
    qr.add_data(data)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()
