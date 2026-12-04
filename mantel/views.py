"""Web pages. Milestone 1: a simple library view to check the import.

The full design (Today, Collection, Weddings, Babies, Vacations) arrives in milestone 2.
"""
import re
from datetime import datetime
from itertools import groupby
from pathlib import Path

from flask import Blueprint, abort, current_app, render_template, request, send_file

from .db import get_db
from .media import derived_path

bp = Blueprint("main", __name__)

ID_RE = re.compile(r"^[0-9a-f]{20}$")
PAGE_SIZE = 240


@bp.app_context_processor
def inject_family():
    return {"family": current_app.config["FAMILY"]}


@bp.app_template_filter("month_label")
def month_label(key):
    if not key:
        return "Date unknown"
    return datetime.strptime(key, "%Y-%m").strftime("%B %Y")


@bp.app_template_filter("nice_date")
def nice_date(row):
    if not row["taken_at"]:
        return "Date unknown"
    dt = datetime.fromisoformat(row["taken_at"])
    precision = row["date_precision"]
    if precision == "year":
        text = str(dt.year)
    elif precision == "month":
        text = dt.strftime("%B %Y")
    else:
        text = f"{dt.strftime('%B')} {dt.day}, {dt.year}"
    return f"About {text}" if precision == "approx" else text


@bp.route("/")
def library():
    page = max(1, request.args.get("page", 1, type=int))
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM media").fetchone()[0]
    rows = db.execute(
        "SELECT id, kind, taken_at FROM media ORDER BY taken_at DESC, id LIMIT ? OFFSET ?",
        (PAGE_SIZE, (page - 1) * PAGE_SIZE),
    ).fetchall()
    months = [
        (key, list(items))
        for key, items in groupby(rows, key=lambda r: (r["taken_at"] or "")[:7] or None)
    ]
    pages = max(1, -(-total // PAGE_SIZE))
    return render_template("library.html", months=months, total=total, page=page, pages=pages)


def _media_or_404(media_id):
    if not ID_RE.match(media_id):
        abort(404)
    row = get_db().execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    if row is None:
        abort(404)
    return row


@bp.route("/photo/<media_id>")
def photo(media_id):
    row = _media_or_404(media_id)
    db = get_db()
    tags = [r["name"] for r in db.execute(
        "SELECT t.name FROM tag t JOIN media_tag mt ON mt.tag_id = t.id WHERE mt.media_id = ? ORDER BY t.name",
        (media_id,),
    )]
    people = [r["name"] for r in db.execute(
        "SELECT name FROM media_person WHERE media_id = ? ORDER BY name", (media_id,)
    )]
    return render_template("photo.html", m=row, tags=tags, people=people)


@bp.route("/m/<media_id>/<size>")
def derived(media_id, size):
    if size not in ("thumb", "view"):
        abort(404)
    _media_or_404(media_id)
    path = derived_path(current_app.config["DATA_DIR"], size, media_id)
    if not path.exists():
        return send_file(Path(current_app.static_folder) / "missing.svg", max_age=60)
    return send_file(path, mimetype="image/jpeg", max_age=60 * 60 * 24 * 30)


@bp.route("/m/<media_id>/original")
def original(media_id):
    row = _media_or_404(media_id)
    root = Path(current_app.config["ORIGINALS_DIR"]).resolve()
    path = (root / row["path"]).resolve()
    if root not in path.parents or not path.exists():
        abort(404)
    return send_file(path, as_attachment=request.args.get("download") == "1", download_name=path.name)
