"""Reading original files and making thumbnails.

Originals are only ever read, never modified.
"""
import hashlib
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps

try:  # iPhone photos are usually HEIC; pillow-heif lets Pillow open them.
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_OK = True
except ImportError:  # pragma: no cover - depends on the machine
    HEIF_OK = False

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff", ".gif", ".webp"}
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".avi", ".3gp"}

# Generated copies: small for grids, large for viewing on a phone.
SIZES = {"thumb": 480, "view": 1600}

EXIF_DATETIME_ORIGINAL = 36867
EXIF_IFD = 0x8769


def kind_of(path):
    ext = Path(path).suffix.lower()
    if ext in PHOTO_EXT:
        return "photo"
    if ext in VIDEO_EXT:
        return "video"
    return None


def sha256_of(path, chunk=1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def derived_path(data_dir, size, media_id):
    return Path(data_dir) / "derived" / size / media_id[:2] / f"{media_id}.jpg"


def read_photo_info(path):
    """Width, height and the EXIF 'date taken' of a photo, where readable."""
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            width, height = im.size
            taken = None
            exif = im.getexif()
            raw = exif.get_ifd(EXIF_IFD).get(EXIF_DATETIME_ORIGINAL) or exif.get(306)
            if raw:
                taken = parse_exif_datetime(raw)
            return width, height, taken
    except Exception:
        return None, None, None


def parse_exif_datetime(value):
    """'2019:07:04 12:00:00' (with optional timezone) -> '2019-07-04T12:00:00'."""
    if not value:
        return None
    value = str(value).strip().replace("\x00", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(value[:19], fmt).isoformat(timespec="seconds")
        except ValueError:
            pass
    for fmt in ("%Y:%m:%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(value[:10], fmt).isoformat(timespec="seconds")
        except ValueError:
            pass
    return None


def make_photo_derivatives(src, data_dir, media_id, force=False):
    made = 0
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        for size, max_side in SIZES.items():
            out = derived_path(data_dir, size, media_id)
            if out.exists() and not force:
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            copy = im.copy()
            copy.thumbnail((max_side, max_side), Image.LANCZOS)
            copy.save(out, "JPEG", quality=82, optimize=True, progressive=True)
            made += 1
    return made


def make_video_derivatives(src, data_dir, media_id, force=False):
    """Grab one frame for the grid. Needs ffmpeg; skipped quietly without it."""
    if not shutil.which("ffmpeg"):
        return 0
    made = 0
    for size, max_side in SIZES.items():
        out = derived_path(data_dir, size, media_id)
        if out.exists() and not force:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg", "-loglevel", "error", "-y", "-ss", "1", "-i", str(src),
            "-frames:v", "1",
            "-vf", f"scale='min({max_side},iw)':'min({max_side},ih)':force_original_aspect_ratio=decrease",
            str(out),
        ]
        if subprocess.run(cmd, capture_output=True).returncode != 0:
            # Very short clips: try the first frame instead.
            cmd[5] = "0"
            subprocess.run(cmd, capture_output=True)
        made += int(out.exists())
    return made
