"""Operator-managed, deliberately small public video gallery.

Only the three explicitly published examples live in durable storage.
User projects and the render queue are never read by these endpoints.
"""
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import threading
from uuid import uuid4

from fastapi import Query, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from .database import SupabaseAuthStore
from .security import COOKIE, fail

MAX_VIDEO = 6 * 1024 * 1024
MAX_POSTER = 512 * 1024
UPLOAD_PATH = re.compile(r"^/api/admin/showcase/[123]$")
REVISION = re.compile(r"^[a-f0-9]{32}$")


def video_range(header, size):
    """Single HTTP byte range; reject malformed or unsatisfiable requests."""
    if header is None:
        return 0, size - 1
    match = re.fullmatch(r"bytes=([0-9]{0,12})-([0-9]{0,12})", header)
    if not match or not any(match.groups()):
        raise ValueError("invalid range")
    first, last = match.groups()
    if not first:
        count = int(last)
        if count == 0:
            raise ValueError("empty suffix")
        return max(0, size - count), size - 1
    start = int(first)
    end = min(int(last), size - 1) if last else size - 1
    if start > end or start >= size:
        raise ValueError("unsatisfiable range")
    return start, end


def inspect_video(data):
    """Validate the intended browser codec/container and generate one small poster."""
    if not 12 <= len(data) <= MAX_VIDEO or data[4:8] != b"ftyp":
        raise ValueError("invalid MP4")
    try:
        with TemporaryDirectory(prefix="headbop-showcase-") as directory:
            source = Path(directory) / "sample.mp4"
            source.write_bytes(data)
            limits = ["-protocol_whitelist", "file,pipe", "-format_whitelist", "mov"]
            probe = subprocess.run([
                "ffprobe", "-v", "error", *limits, "-show_entries",
                "format=duration:stream=codec_type,codec_name,width,height,pix_fmt",
                "-of", "json", str(source),
            ], capture_output=True, check=True, timeout=15)
            info = json.loads(probe.stdout)
            duration = float(info["format"]["duration"])
            streams = info["streams"]
            videos = [stream for stream in streams if stream.get("codec_type") == "video"]
            audios = [stream for stream in streams if stream.get("codec_type") == "audio"]
            if (not math.isfinite(duration) or not 0.5 <= duration <= 30
                    or len(videos) != 1 or len(audios) > 1
                    or len(streams) != len(videos) + len(audios)
                    or any(stream.get("codec_name") != "aac" for stream in audios)):
                raise ValueError("invalid streams")
            video = videos[0]
            width, height = int(video["width"]), int(video["height"])
            if (video.get("codec_name") != "h264" or video.get("pix_fmt") != "yuv420p"
                    or not 32 <= width <= 1920 or not 32 <= height <= 1920
                    or width * height > 1920 * 1080):
                raise ValueError("unsupported video")
            poster = subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", *limits, "-threads", "1",
                "-i", str(source), "-map", "0:v:0", "-an", "-sn", "-dn",
                "-filter_threads", "1", "-vf", "scale=480:480:force_original_aspect_ratio=decrease",
                "-frames:v", "1", "-threads", "1", "-c:v", "mjpeg", "-f", "image2pipe", "pipe:1",
            ], capture_output=True, check=True, timeout=25).stdout
            if not 0 < len(poster) <= MAX_POSTER or not poster.startswith(b"\xff\xd8"):
                raise ValueError("invalid poster")
            return duration, poster
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("invalid showcase video") from exc


class Showcase:
    def __init__(self, auth):
        self.auth = auth
        self.upload_lock = threading.Lock()
        if not isinstance(auth, SupabaseAuthStore):
            with auth._connect() as db:
                db.executescript(Path(__file__).with_suffix(".sql").read_text())

    def manifest(self):
        with self.auth._connect() as db:
            rows = db.execute(
                "SELECT slot,title,revision,duration,updated_at FROM showcase_videos ORDER BY slot"
            ).fetchall()
        videos = []
        for row in rows:
            item = dict(row)
            base = f"/showcase/{item['slot']}/{item['revision']}"
            item.update(video_url=base + "/video.mp4", poster_url=base + "/poster.jpg")
            videos.append(item)
        return {"videos": videos}

    def publish(self, slot, title, data):
        duration, poster = inspect_video(data)
        with self.auth._connect() as db:
            db.execute(
                """INSERT INTO showcase_videos(slot,title,revision,video,poster,duration,updated_at)
                   VALUES(?,?,?,?,?,?,?)
                   ON CONFLICT(slot) DO UPDATE SET title=excluded.title,revision=excluded.revision,
                   video=excluded.video,poster=excluded.poster,duration=excluded.duration,
                   updated_at=excluded.updated_at""",
                (slot, title, uuid4().hex, data, poster, duration, self.auth.clock()),
            )
        return self.manifest()

    def remove(self, slot):
        with self.auth._connect() as db:
            db.execute("DELETE FROM showcase_videos WHERE slot=?", (slot,))
        return self.manifest()

    def media(self, slot, revision, kind, range_header, head=False):
        if slot not in (1, 2, 3) or not REVISION.fullmatch(revision):
            return Response(status_code=404)
        field = {"video.mp4": "video", "poster.jpg": "poster"}.get(kind)
        if not field:
            return Response(status_code=404)
        with self.auth._connect() as db:
            row = db.execute(
                f"SELECT length({field}) AS size FROM showcase_videos WHERE slot=? AND revision=?",
                (slot, revision),
            ).fetchone()
            if row is None:
                return Response(status_code=404)
            size = row["size"]
            headers = {"Accept-Ranges": "bytes", "Cache-Control": "public, max-age=120"}
            try:
                start, end = video_range(range_header, size)
            except ValueError:
                return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
            count = end - start + 1
            if not head:
                # Only a bounded slice is retrieved from the private database.
                item = db.execute(
                    f"SELECT substr({field},?,?) AS data FROM showcase_videos WHERE slot=? AND revision=?",
                    (start + 1, count, slot, revision),
                ).fetchone()
                if item is None:
                    return Response(status_code=404)
                data = bytes(item["data"])
            else:
                data = b""
        headers["Content-Length"] = str(count)
        if range_header is not None:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        return Response(data, status_code=206 if range_header is not None else 200,
                        media_type="video/mp4" if field == "video" else "image/jpeg", headers=headers)


def install_showcase(app, gallery, analytics):
    def require_admin(request):
        analytics.require_admin(request.cookies.get(COOKIE))

    def valid_slot(slot):
        if slot not in (1, 2, 3):
            fail(404, "showcase_slot_invalid")

    @app.get("/showcase", include_in_schema=False)
    def public_manifest():
        return gallery.manifest()

    @app.api_route("/showcase/{slot}/{revision}/{kind}", methods=["GET", "HEAD"], include_in_schema=False)
    def media(slot: int, revision: str, kind: str, request: Request):
        return gallery.media(slot, revision, kind, request.headers.get("range"),
                             head=request.method == "HEAD")

    @app.get("/api/admin/showcase")
    def admin_manifest(request: Request):
        require_admin(request)
        return gallery.manifest()

    @app.post("/api/admin/showcase/{slot}")
    async def upload(slot: int, request: Request, title: str = Query(min_length=1, max_length=64)):
        valid_slot(slot)
        await run_in_threadpool(require_admin, request)
        if request.headers.get("content-type", "").split(";", 1)[0].lower() != "video/mp4":
            fail(422, "showcase_invalid_video")
        title = title.strip()
        if not title or any(ord(char) < 32 for char in title):
            fail(422, "showcase_invalid_title")
        if not gallery.upload_lock.acquire(blocking=False):
            fail(429, "showcase_busy")
        try:
            data = await request.body()
            if len(data) > MAX_VIDEO:
                fail(413, "upload_too_large")
            try:
                return await run_in_threadpool(gallery.publish, slot, title, data)
            except ValueError:
                fail(422, "showcase_invalid_video")
        finally:
            gallery.upload_lock.release()

    @app.delete("/api/admin/showcase/{slot}")
    def delete(slot: int, request: Request):
        valid_slot(slot)
        require_admin(request)
        if not gallery.upload_lock.acquire(blocking=False):
            fail(429, "showcase_busy")
        try:
            return gallery.remove(slot)
        finally:
            gallery.upload_lock.release()
