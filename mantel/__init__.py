"""Mantel: a private family photo archive."""
import os
import tomllib
from pathlib import Path

import click
from flask import Flask

from . import db

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_settings(path=None):
    path = Path(path or os.environ.get("MANTEL_CONFIG") or PROJECT_ROOT / "config.toml")
    if not path.exists():
        raise click.ClickException(
            f"No settings file at {path}. Copy config.example.toml to config.toml and edit it."
        )
    with open(path, "rb") as f:
        settings = tomllib.load(f)
    settings["originals_dir"] = str(Path(settings["originals_dir"]).expanduser())
    settings["data_dir"] = str(Path(settings["data_dir"]).expanduser())
    settings.setdefault("family", {})
    return settings


def create_app(settings=None):
    settings = settings or load_settings()
    data_dir = Path(settings["data_dir"])
    data_dir.mkdir(parents=True, exist_ok=True)

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=settings.get("secret_key", "dev"),
        ORIGINALS_DIR=settings["originals_dir"],
        DATA_DIR=str(data_dir),
        DB_PATH=str(data_dir / "mantel.db"),
        FAMILY={
            "name": "The Family Archive",
            "label": "Family",
            "monogram": "F",
            "accent": "#8A4B2F",
            **settings["family"],
        },
    )

    conn = db.connect(app.config["DB_PATH"])
    db.init_schema(conn)
    conn.close()

    app.teardown_appcontext(db.close_db)

    from .views import bp

    app.register_blueprint(bp)
    register_commands(app)
    return app


def register_commands(app):
    @app.cli.command("import")
    @click.option("--folder", help="Folder to import (default: originals_dir from config.toml).")
    @click.option("--no-thumbnails", is_flag=True, help="Only read metadata; make thumbnails later.")
    def import_command(folder, no_thumbnails):
        """Add new photos and videos from the originals folder."""
        from .importer import import_folder

        folder = folder or app.config["ORIGINALS_DIR"]
        click.echo(f"Importing from {folder}")
        conn = db.connect(app.config["DB_PATH"])
        report = import_folder(
            conn, folder, app.config["DATA_DIR"], progress=click.echo, thumbnails=not no_thumbnails
        )
        conn.close()
        click.echo(
            f"\nDone. Added {report.added}, updated {report.updated}, "
            f"already in the archive {report.unchanged}, duplicates skipped {report.duplicates}."
        )
        click.echo(f"Thumbnails made: {report.thumbnails}")
        if report.no_date:
            click.echo(f"{report.no_date} had no 'date taken'; they use the file date, marked approximate.")
        if report.problems:
            click.echo(f"\n{len(report.problems)} problem(s):")
            for line in report.problems[:50]:
                click.echo(f"  - {line}")

    @app.cli.command("stats")
    def stats_command():
        """Show what's in the archive."""
        conn = db.connect(app.config["DB_PATH"])
        q = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
        photos = q("SELECT COUNT(*) FROM media WHERE kind='photo'")
        videos = q("SELECT COUNT(*) FROM media WHERE kind='video'")
        click.echo(f"Photos: {photos}")
        click.echo(f"Videos: {videos}")
        click.echo(f"Earliest: {q('SELECT MIN(taken_at) FROM media')}")
        click.echo(f"Latest:   {q('SELECT MAX(taken_at) FROM media')}")
        click.echo(f"Albums and keywords: {q('SELECT COUNT(*) FROM tag')}")
        click.echo(f"Named people: {q('SELECT COUNT(DISTINCT name) FROM media_person')}")
        conn.close()
