"""Normalize Discord uploads and fetch bounded board photo chunks."""
import hashlib
from dataclasses import dataclass
from io import BytesIO

MAX_UPLOAD = 8 * 1024 * 1024
MAX_PIXELS = 24_000_000
MAX_EDGE = 416
MAX_PHOTO = 65536
CHUNK_SIZE = 2048


@dataclass(frozen=True)
class Photo:
    data: bytes
    width: int
    height: int

    def metadata(self):
        return {"size": len(self.data), "width": self.width, "height": self.height,
                "sha256": hashlib.sha256(self.data).hexdigest()}


def prepare_photo(payload):
    from PIL import Image, ImageOps, UnidentifiedImageError

    if not 0 < len(payload) <= MAX_UPLOAD:
        raise ValueError("Choose a JPEG or PNG under 8 MiB.")
    try:
        with Image.open(BytesIO(payload), formats=("JPEG", "PNG")) as source:
            if source.width * source.height > MAX_PIXELS or getattr(source, "n_frames", 1) != 1:
                raise ValueError("Choose a single photo under 24 megapixels.")
            oriented = ImageOps.exif_transpose(source)
            oriented.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
            rgba = oriented.convert("RGBA")
            rgb = Image.new("RGB", rgba.size, "#fff8ef")
            rgb.paste(rgba, mask=rgba.getchannel("A"))
            for quality in (85, 70, 55, 40):
                result = BytesIO()
                rgb.save(result, format="JPEG", quality=quality, optimize=True, progressive=False)
                if result.tell() <= MAX_PHOTO:
                    return Photo(result.getvalue(), rgb.width, rgb.height)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Could not read that JPEG or PNG.") from exc
    raise ValueError("Photo is too detailed to fit the display limit.")
