"""Import an Apple Photos export (made with osxphotos) or any folder of photos.

Safe to run again and again: files already in the archive are skipped, moved
files are found by their content, and anything typed into the app (captions,
collections) is never overwritten.
"""
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import media as m


@dataclass
class ImportReport:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    duplicates: int = 0
    thumbnails: int = 0
    no_date: int = 0
    problems: list = field(default_factory=list)


def find_media(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            path = Path(dirpath) / name
            if m.kind_of(path):
                yield path


# --- sidecars ---------------------------------------------------------------

def load_sidecar(path):
    """osxphotos writes exiftool-style JSON next to each file: IMG_1.HEIC.json."""
    for candidate in (Path(str(path) + ".json"), path.with_suffix(".json")):
        if candidate.exists() and candidate != path:
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                return {}
            if isinstance(data, list):
                data = data[0] if data else {}
            # Drop the group prefix: 'EXIF:DateTimeOriginal' -> 'DateTimeOriginal'.
            flat = {}
            for key, value in data.items():
                flat.setdefault(key.split(":")[-1], value)
            return flat
    return {}


def _first(meta, *keys):
    for key in keys:
        value = meta.get(key)
        if value not in (None, "", []):
            return value
    return None


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [s.strip() for s in str(value).split(",") if s.strip()]


def _gps(meta, axis):
    value = meta.get(f"GPS{axis}")
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    ref = str(meta.get(f"GPS{axis}Ref", "")).upper()
    if ref.startswith(("S", "W")) and number > 0:
        number = -number
    return number


def metadata_for(path, meta):
    """Pull the fields Mantel cares about from a sidecar, falling back to the file."""
    kind = m.kind_of(path)
    width = height = exif_taken = None
    if kind == "photo":
        width, height, exif_taken = m.read_photo_info(path)

    taken, source, precision = None, None, "exact"
    raw = _first(meta, "DateTimeOriginal", "CreationDate", "CreateDate", "DateCreated")
    if raw:
        taken, source = m.parse_exif_datetime(raw), "sidecar"
    if not taken and exif_taken:
        taken, source = exif_taken, "exif"
    if not taken:
        # Last resort: the file's own date. Often the scan or copy date, so mark it approximate.
        taken = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
        source, precision = "file", "approx"

    return {
        "kind": kind,
        "width": width or meta.get("ImageWidth"),
        "height": height or meta.get("ImageHeight"),
        "taken_at": taken,
        "date_source": source,
        "date_precision": precision,
        "title": _first(meta, "Title", "ObjectName"),
        "description": _first(meta, "Description", "ImageDescription", "Caption-Abstract"),
        "latitude": _gps(meta, "Latitude"),
        "longitude": _gps(meta, "Longitude"),
        "tags": sorted(set(_as_list(_first(meta, "Subject", "Keywords", "TagsList")))),
        "people": sorted(set(_as_list(meta.get("PersonInImage")))),
    }


# --- database ---------------------------------------------------------------

def _set_tags(conn, media_id, tags, people):
    conn.execute("DELETE FROM media_tag WHERE media_id = ?", (media_id,))
    for name in tags:
        conn.execute("INSERT OR IGNORE INTO tag (name) VALUES (?)", (name,))
        tag_id = conn.execute("SELECT id FROM tag WHERE name = ?", (name,)).fetchone()[0]
        conn.execute("INSERT OR IGNORE INTO media_tag VALUES (?, ?)", (media_id, tag_id))
    conn.execute("DELETE FROM media_person WHERE media_id = ?", (media_id,))
    for name in people:
        conn.execute("INSERT OR IGNORE INTO media_person VALUES (?, ?)", (media_id, name))


def import_folder(conn, originals_dir, data_dir, progress=None, thumbnails=True):
    originals_dir = Path(originals_dir).expanduser().resolve()
    data_dir = Path(data_dir).expanduser()
    report = ImportReport()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    known_paths = {
        row["path"]: row for row in conn.execute("SELECT id, path, size_bytes, mtime FROM media")
    }

    for i, path in enumerate(find_media(originals_dir), 1):
        rel = path.relative_to(originals_dir).as_posix()
        stat = path.stat()
        if progress and i % 50 == 0:
            progress(f"  {i} files checked…")

        known = known_paths.get(rel)
        if known and known["size_bytes"] == stat.st_size and known["mtime"] == stat.st_mtime:
            report.unchanged += 1
            continue

        try:
            digest = m.sha256_of(path)
            meta = metadata_for(path, load_sidecar(path))
        except Exception as exc:  # unreadable file: note it and carry on
            report.problems.append(f"{rel}: {exc}")
            continue

        media_id = digest[:20]
        existing = conn.execute("SELECT id, path FROM media WHERE sha256 = ?", (digest,)).fetchone()

        if existing and existing["path"] != rel and (originals_dir / existing["path"]).exists():
            report.duplicates += 1  # same photo stored twice; keep the first copy
            continue

        if existing:
            conn.execute(
                "UPDATE media SET path = ?, size_bytes = ?, mtime = ? WHERE id = ?",
                (rel, stat.st_size, stat.st_mtime, existing["id"]),
            )
            _set_tags(conn, existing["id"], meta["tags"], meta["people"])
            report.updated += 1
        else:
            conn.execute(
                """INSERT INTO media (id, sha256, path, size_bytes, mtime, kind, width, height,
                       taken_at, date_precision, date_source, added_at, source, title, caption,
                       latitude, longitude)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'import', ?, ?, ?, ?)""",
                (
                    media_id, digest, rel, stat.st_size, stat.st_mtime, meta["kind"],
                    meta["width"], meta["height"], meta["taken_at"], meta["date_precision"],
                    meta["date_source"], now, meta["title"], meta["description"],
                    meta["latitude"], meta["longitude"],
                ),
            )
            _set_tags(conn, media_id, meta["tags"], meta["people"])
            report.added += 1
            if meta["date_source"] == "file":
                report.no_date += 1

        if thumbnails:
            try:
                make = m.make_photo_derivatives if meta["kind"] == "photo" else m.make_video_derivatives
                report.thumbnails += make(path, data_dir, existing["id"] if existing else media_id)
            except Exception as exc:
                report.problems.append(f"{rel}: thumbnail failed ({exc})")

        if i % 100 == 0:
            conn.commit()

    conn.commit()
    return report
