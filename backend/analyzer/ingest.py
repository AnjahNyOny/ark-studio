"""
Video ingestion (local file drop or URL via yt-dlp) and ffprobe metadata extraction.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any


def slugify(text: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip().lower()).strip("-")
    return clean[:48] or f"project-{int(time.time())}"


def canonical_aspect_ratio(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "16:9"
    ratio = width / height
    candidates = [
        ("9:16", 9 / 16),
        ("4:5", 4 / 5),
        ("1:1", 1.0),
        ("4:3", 4 / 3),
        ("16:9", 16 / 9),
        ("2.39:1", 2.39),
    ]
    best_label, _ = min(candidates, key=lambda item: abs(ratio - item[1]))
    return best_label


def probe_video_metadata(video_path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    info = json.loads(res.stdout)

    streams = info.get("streams", [])
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video_stream:
        raise ValueError(f"Aucun flux vidéo détecté dans {video_path}")

    width = int(video_stream.get("width", 0))
    height = int(video_stream.get("height", 0))

    fps_raw = video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "24/1"
    if "/" in fps_raw:
        num, den = fps_raw.split("/", 1)
        fps = float(num) / float(den) if float(den) != 0 else 24.0
    else:
        fps = float(fps_raw or 24.0)

    duration = float(
        video_stream.get("duration")
        or info.get("format", {}).get("duration")
        or 0.0
    )

    return {
        "filename": video_path.name,
        "width": width,
        "height": height,
        "aspect_ratio": canonical_aspect_ratio(width, height),
        "fps": round(fps, 3),
        "total_frames": int(math.ceil(duration * fps)),
        "duration_sec": round(duration, 3),
        "video_codec": video_stream.get("codec_name", "unknown"),
        "has_audio": audio_stream is not None,
    }


def ingest_local_file(source_file: Path, project_dir: Path) -> Path:
    project_dir.mkdir(parents=True, exist_ok=True)
    ext = source_file.suffix.lower() or ".mp4"
    dest = project_dir / f"source{ext}"
    if source_file.resolve() != dest.resolve():
        shutil.copy2(source_file, dest)
    return dest


def ingest_url(url: str, project_dir: Path) -> Path:
    project_dir.mkdir(parents=True, exist_ok=True)
    output_tpl = str(project_dir / "source.%(ext)s")
    cmd = [
        "yt-dlp",
        "--no-playlist",
        "-f",
        "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "-o",
        output_tpl,
        url,
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    candidates = sorted(project_dir.glob("source.*"))
    if not candidates:
        raise RuntimeError(f"Échec du téléchargement de la vidéo depuis {url}")
    return candidates[0]
