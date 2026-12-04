# Mantel

Mantel is a private photo archive for families. It's a home for the photographs, videos and children's artwork that matter most, kept on hardware the family owns and backed up across relatives' homes.

Like the shelf where a family sets out its favorite framed pictures, Mantel is curated rather than complete. Each day it brings back a shared Photo of the Day and memories from years past. Weddings, babies, trips and everyday life are easy to browse from any phone, and adding a favorite takes a few taps. There are no ads, likes or algorithms, and no automatic camera-roll uploads.

Each family runs its own Mantel with its own name, monogram and colors. The original photos stay in standard file formats on the family's own drives, so the archive outlasts the app.

The application is replaceable. The family archive is not.

---

## What lives where

| | Where | In Git? |
|---|---|---|
| App code (this repository) | GitHub + each server | Yes |
| Original photos and videos | `originals_dir` on family drives | **Never** |
| Database and thumbnails | `data_dir` on family drives | **Never** |
| Settings (`config.toml`) | Each server | **Never** |

`.gitignore` blocks photo, video and database files, so they can't be committed by accident.

## Running it on a Mac (for testing)

You need [uv](https://docs.astral.sh/uv/) (it installs the right Python for you).

```bash
cd path/to/mantel
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt

cp config.example.toml config.toml
open -e config.toml          # check originals_dir and data_dir, then save

flask --app mantel import    # reads the photos, makes thumbnails
flask --app mantel stats     # quick summary
flask --app mantel run --port 5050
```

Then open <http://127.0.0.1:5050>. (Port 5050 because macOS uses 5000 for AirPlay.)

Each new Terminal window needs `source .venv/bin/activate` again before the `flask` commands.

Video thumbnails need ffmpeg (`brew install ffmpeg`). Without it, videos still import and play; they just show a placeholder in the grid.

## Importing

`flask --app mantel import` reads every photo and video under `originals_dir`:

- **Dates** come from the Apple Photos export's sidecar files, then the photo's own EXIF data. Files with neither use the file date and are marked *approximate*.
- **Albums and keywords** from Apple Photos become tags (export with `--keyword-template "{folder_album}"`).
- **Named faces** from Apple Photos are kept.
- **Originals are never changed or moved.**
- It's safe to run again. Unchanged files are skipped, duplicates are detected by content, and anything typed into the app is never overwritten.

## Roadmap

1. **Foundation:** database, import, thumbnails, simple library view ← *you are here*
2. Browsing: Today, Collection, Weddings, Babies, Vacations
3. Move to the Raspberry Pi
4. Family logins and access from anywhere
5. Adding photos from phones
6. Settings, icon and distributed backups
