"""Normalize untrusted profile photos to small, metadata-free PNGs."""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from db import get_connection

MAX_UPLOAD = 2 * 1024 * 1024


def normalize_avatar(stream):
    original = stream.read(MAX_UPLOAD + 1)
    if len(original) > MAX_UPLOAD:
        raise ValueError("Choose an image smaller than 2 MB.")
    try:
        with Image.open(BytesIO(original), formats=("JPEG", "PNG", "WEBP")) as photo:
            if photo.width * photo.height > 16_000_000:
                raise ValueError("Choose an image with at most 16 megapixels.")
            normalized = ImageOps.fit(ImageOps.exif_transpose(photo).convert("RGBA"), (128, 128))
            # A fresh image avoids preserving metadata carried by decoder operations.
            clean = Image.new("RGBA", normalized.size)
            clean.paste(normalized)
            output = BytesIO()
            clean.save(output, format="PNG")
            return output.getvalue()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("Choose a valid JPEG, PNG, or WebP image.") from None


def save_avatar(actor, avatar):
    with get_connection() as conn:
        result = conn.execute(
            """
            UPDATE sandbox.web_accounts SET avatar_png = %s
            WHERE username = %s AND enabled AND auth_version = %s
            """, (avatar, actor["username"], actor["auth_version"]),
        )
        if not result.rowcount:
            raise PermissionError("Sign in again before changing your profile.")


def load_avatar(username):
    with get_connection() as conn:
        return conn.execute(
            "SELECT avatar_png FROM sandbox.web_accounts WHERE username = %s AND enabled",
            (username,),
        ).fetchone()
