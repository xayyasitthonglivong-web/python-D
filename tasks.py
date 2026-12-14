import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from celery import Celery
from sqlalchemy import select
from database import SessionLocal
from models import Job

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_DIR", "downloads")).resolve()
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
celery_app = Celery("video_tasks", broker=REDIS_URL, backend=REDIS_URL)
celery_app.conf.update(
    task_track_started=True,
    beat_schedule={"cleanup-expired-files": {
        "task": "tasks.cleanup_expired", "schedule": 900.0
    }},
    timezone="UTC",
)

def locate_ffmpeg():
    found = shutil.which("ffmpeg")
    if found:
        return str(Path(found).resolve().parent)
    local = os.getenv("LOCALAPPDATA", "")
    if local:
        matches = sorted(Path(local, "Microsoft", "WinGet", "Packages").glob(
            "Gyan.FFmpeg.Shared*/ffmpeg-*/bin/ffmpeg.exe"
        ))
        if matches:
            return str(matches[-1].parent)
    return None

@celery_app.task(name="tasks.download_video", bind=True)
def download_video(self, job_id: str):
    import yt_dlp
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if not job:
            return
        job.status = "processing"
        job.progress = 0
        job.error = ""
        db.commit()

        final_path = {"value": ""}
        def progress_hook(data):
            current = db.get(Job, job_id)
            if not current:
                return
            if data.get("status") == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate")
                if total:
                    current.progress = min(round(data.get("downloaded_bytes", 0) / total * 100, 1), 99.0)
                current.status = "processing"
                db.commit()
            elif data.get("status") == "finished":
                current.progress = max(current.progress, 99.0)
                db.commit()

        def postprocessor_hook(data):
            info = data.get("info_dict") or {}
            candidate = info.get("filepath") or info.get("_filename")
            if candidate:
                final_path["value"] = str(candidate)

        output_template = str(DOWNLOAD_DIR / "%(id)s_%(title).100B.%(ext)s")
        selected_format = job.format_id or "best"
        if selected_format == "best":
            selected_format = "bestvideo*+bestaudio/best"
        opts = {
            "outtmpl": output_template,
            "noplaylist": True,
            "restrictfilenames": True,
            "windowsfilenames": True,
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
            "quiet": True,
            "no_warnings": True,
            "format": "bestaudio/best" if job.audio_only else selected_format,
            "merge_output_format": "mp4",
            "max_filesize": int(os.getenv("MAX_DOWNLOAD_BYTES", str(5 * 1024 * 1024 * 1024))),
            "continuedl": True,
            "retries": 3,
            "fragment_retries": 3,
            "socket_timeout": 25,
        }
        ffmpeg_dir = locate_ffmpeg()
        if ffmpeg_dir:
            opts["ffmpeg_location"] = ffmpeg_dir
        if job.audio_only:
            opts["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }]

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(job.url, download=True)
            prepared = ydl.prepare_filename(info)

        candidates = [
            final_path["value"],
            info.get("filepath"),
            prepared,
        ]
        if job.audio_only:
            candidates.insert(0, os.path.splitext(prepared)[0] + ".mp3")
        else:
            candidates.insert(0, os.path.splitext(prepared)[0] + ".mp4")
        actual = next((Path(p).resolve() for p in candidates if p and Path(p).is_file()), None)
        if actual is None or actual.parent != DOWNLOAD_DIR:
            raise RuntimeError("à¸”à¸²à¸§à¸™à¹Œà¹‚à¸«à¸¥à¸”à¹€à¸ªà¸£à¹‡à¸ˆà¹à¸•à¹ˆà¹„à¸¡à¹ˆà¸žà¸šà¹„à¸Ÿà¸¥à¹Œà¸œà¸¥à¸¥à¸±à¸žà¸˜à¹Œ à¸•à¸£à¸§à¸ˆà¸ªà¸­à¸šà¸£à¸¹à¸›à¹à¸šà¸šà¹„à¸Ÿà¸¥à¹Œà¸«à¸£à¸·à¸­ FFmpeg")
        current = db.get(Job, job_id)
        if current:
            current.filename = actual.name
            current.title = info.get("title") or current.title
            current.thumbnail = info.get("thumbnail") or current.thumbnail
            current.status = "completed"
            current.progress = 100
            current.error = ""
            db.commit()
    except Exception as exc:
        current = db.get(Job, job_id)
        if current:
            current.status = "failed"
            current.error = str(exc)[:900]
            db.commit()
    finally:
        db.close()

@celery_app.task(name="tasks.cleanup_expired")
def cleanup_expired():
    cutoff = datetime.utcnow() - timedelta(days=7)
    db = SessionLocal()
    try:
        old = db.scalars(select(Job).where(
            Job.created_at < cutoff,
            Job.status == "completed"
        )).all()
        for job in old:
            if job.filename:
                path = (DOWNLOAD_DIR / Path(job.filename).name).resolve()
                if path.parent == DOWNLOAD_DIR and path.is_file():
                    try:
                        path.unlink()
                    except OSError:
                        continue
            job.filename = ""
            job.status = "expired"
        db.commit()
    finally:
        db.close()

