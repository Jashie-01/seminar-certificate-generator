"""PNG validation and lookup for organizer-managed signatory signatures."""

import base64
import binascii
import io

from PIL import Image, UnidentifiedImageError

MAX_SIGNATURE_BYTES = 512 * 1024
SIGNATURE_DATA_PREFIX = "data:image/png;base64,"


def decode_signature_png(data_url):
    if not data_url.startswith(SIGNATURE_DATA_PREFIX):
        raise ValueError("Draw a signature before saving.")

    encoded = data_url[len(SIGNATURE_DATA_PREFIX):]
    max_encoded_length = ((MAX_SIGNATURE_BYTES + 2) // 3) * 4
    if not encoded or len(encoded) > max_encoded_length:
        raise ValueError("The signature image is empty or too large.")

    try:
        image_bytes = base64.b64decode(encoded, validate=True)
        if len(image_bytes) > MAX_SIGNATURE_BYTES:
            raise ValueError("The signature image is too large.")
        with Image.open(io.BytesIO(image_bytes)) as image:
            if image.format != "PNG" or image.width > 2048 or image.height > 1024:
                raise ValueError("Use a PNG signature image within the size limits.")
            image.load()
            if "A" not in image.getbands() or image.getchannel("A").getbbox() is None:
                raise ValueError("Draw a signature before saving.")
    except (
        binascii.Error,
        EOFError,
        Image.DecompressionBombError,
        OSError,
        UnidentifiedImageError,
        ValueError,
    ) as exc:
        raise ValueError(
            "That signature image is not a valid, non-empty PNG. Please draw it again."
        ) from exc

    return image_bytes


def signature_images_for_signatories(con, signatories):
    images = {}
    for signatory in signatories:
        name = signatory["name"].strip()
        if not name:
            continue
        row = con.execute(
            "SELECT signature_png FROM signatory_signatures "
            "WHERE name=? COLLATE NOCASE",
            (name,),
        ).fetchone()
        if row:
            images[name.casefold()] = row["signature_png"]
    return images
