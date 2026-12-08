"""
Frame-accurate cut detection, rhythm/pacing metrics, keyframe & clip extraction,
and storyboard contact sheet generation.
"""

from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from scenedetect import AdaptiveDetector, ContentDetector, detect


def detect_shots(video_path: Path, duration_sec: float, fps: float = 24.0) -> list[dict[str, Any]]:
    """
    Detect scene cuts using PySceneDetect AdaptiveDetector with ContentDetector fallback.
    Always returns at least 1 shot covering the full video if no cuts are present.
    """
    min_scene_frames = max(6, int(round(fps * 0.35)))
    scene_list = detect(
        str(video_path),
        AdaptiveDetector(adaptive_threshold=2.8, min_scene_len=min_scene_frames),
    )
    if not scene_list:
        scene_list = detect(
            str(video_path),
            ContentDetector(threshold=24.0, min_scene_len=min_scene_frames),
        )

    shots: list[dict[str, Any]] = []
    if not scene_list:
        shots.append(
            {
                "shot_number": 1,
                "start_sec": 0.0,
                "end_sec": round(duration_sec, 3),
                "duration_sec": round(duration_sec, 3),
                "start_frame": 0,
                "end_frame": max(1, int(round(duration_sec * fps))),
            }
        )
        return shots

    for idx, (start_tc, end_tc) in enumerate(scene_list, start=1):
        s_sec = round(float(start_tc.seconds), 3)
        e_sec = round(min(float(end_tc.seconds), duration_sec), 3)
        if e_sec <= s_sec:
            continue
        shots.append(
            {
                "shot_number": idx,
                "start_sec": s_sec,
                "end_sec": e_sec,
                "duration_sec": round(e_sec - s_sec, 3),
                "start_frame": int(start_tc.frame_num),
                "end_frame": int(end_tc.frame_num),
            }
        )

    if not shots:
        shots.append(
            {
                "shot_number": 1,
                "start_sec": 0.0,
                "end_sec": round(duration_sec, 3),
                "duration_sec": round(duration_sec, 3),
                "start_frame": 0,
                "end_frame": max(1, int(round(duration_sec * fps))),
            }
        )
    return shots


def compute_pacing_profile(shots: list[dict[str, Any]], total_duration: float) -> dict[str, Any]:
    durations = [s["duration_sec"] for s in shots] or [total_duration]
    asl = sum(durations) / len(durations)
    cuts_per_min = (max(0, len(shots) - 1) / total_duration * 60.0) if total_duration > 0 else 0.0

    if asl < 1.8:
        tempo_label = "Montage Hyper-Nerveux / Impact Publicitaire (< 1.8s / plan)"
    elif asl < 3.2:
        tempo_label = "Cinéma Dynamique Moderne (1.8s – 3.2s / plan)"
    elif asl < 5.5:
        tempo_label = "Rythme Narratif Équilibré (3.2s – 5.5s / plan)"
    else:
        tempo_label = "Plan-Séquence / Cinéma Contemplatif (> 5.5s / plan)"

    return {
        "shot_count": len(shots),
        "total_duration_sec": round(total_duration, 2),
        "average_shot_length_sec": round(asl, 2),
        "fastest_shot_sec": round(min(durations), 2),
        "longest_shot_sec": round(max(durations), 2),
        "cuts_per_minute": round(cuts_per_min, 1),
        "tempo_label_fr": tempo_label,
    }


def _extract_single_frame(video_path: Path, timestamp_sec: float, out_path: Path) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{max(0.0, timestamp_sec):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def _extract_shot_clip(video_path: Path, start_sec: float, end_sec: float, out_path: Path) -> None:
    dur = max(0.15, end_sec - start_sec)
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{start_sec:.3f}",
        "-i",
        str(video_path),
        "-t",
        f"{dur:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def _build_shot_filmstrip(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    shot_number: int,
    out_path: Path,
    num_frames: int = 6,
) -> None:
    """
    Build a 2x3 labeled 6-frame temporal motion filmstrip across a single shot
    (0%, 20%, 40%, 60%, 80%, 100%) so subtle physical mechanics (door hinges,
    arm gestures, background actor trajectories) are never missed between Start & End.
    """
    dur = max(0.12, end_sec - start_sec)
    margin = min(0.06, dur * 0.1)
    t0 = start_sec + margin
    t1 = max(t0, end_sec - margin)
    timestamps = [
        round(t0 + (t1 - t0) * i / max(1, num_frames - 1), 3)
        for i in range(num_frames)
    ]

    tiles: list[tuple[float, Image.Image]] = []
    tmp_files: list[Path] = []
    for idx, ts in enumerate(timestamps):
        tmp_img = out_path.parent / f".tmp_s{shot_number}_{idx}.jpg"
        tmp_files.append(tmp_img)
        _extract_single_frame(video_path, ts, tmp_img)
        if tmp_img.exists():
            with Image.open(tmp_img) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((420, 240))
                tiles.append((ts - start_sec, rgb.copy()))

    for tf in tmp_files:
        tf.unlink(missing_ok=True)

    if not tiles:
        return

    tw, th = tiles[0][1].size
    cols, rows = 3, 2
    header_h = 24
    pad = 8
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * (th + header_h) + (rows + 1) * pad), (15, 16, 20))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()

    for i, (rel_t, im) in enumerate(tiles):
        r, c = divmod(i, cols)
        x = pad + c * (tw + pad)
        y = pad + r * (th + header_h + pad)
        draw.text((x + 6, y + 5), f"PLAN #{shot_number:02d}  +{rel_t:.2f}s", fill=(130, 245, 185), font=font)
        sheet.paste(im, (x, y + header_h))

    sheet.save(out_path, quality=88)


def extract_shot_media(video_path: Path, shots: list[dict[str, Any]], project_dir: Path) -> list[dict[str, Any]]:
    """
    Extract Start, Mid, End keyframes, a 6-frame temporal filmstrip, and a loopable MP4 preview clip for each shot.
    """
    shots_dir = project_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    for shot in shots:
        n = shot["shot_number"]
        s = shot["start_sec"]
        e = shot["end_sec"]
        dur = max(0.1, e - s)
        margin = min(0.08, dur * 0.15)

        t_start = s + margin
        t_mid = s + (dur * 0.5)
        t_end = max(t_start, e - margin)

        start_img = shots_dir / f"shot_{n:03d}_start.jpg"
        mid_img = shots_dir / f"shot_{n:03d}_mid.jpg"
        end_img = shots_dir / f"shot_{n:03d}_end.jpg"
        filmstrip_img = shots_dir / f"shot_{n:03d}_filmstrip.jpg"
        clip_mp4 = shots_dir / f"shot_{n:03d}_clip.mp4"

        _extract_single_frame(video_path, t_start, start_img)
        _extract_single_frame(video_path, t_mid, mid_img)
        _extract_single_frame(video_path, t_end, end_img)
        _build_shot_filmstrip(video_path, s, e, n, filmstrip_img)
        _extract_shot_clip(video_path, s, e, clip_mp4)

        shot["media"] = {
            "start_frame": f"shots/{start_img.name}",
            "mid_frame": f"shots/{mid_img.name}",
            "end_frame": f"shots/{end_img.name}",
            "filmstrip": f"shots/{filmstrip_img.name}",
            "clip": f"shots/{clip_mp4.name}",
        }

    return shots


def build_contact_sheet(shots: list[dict[str, Any]], project_dir: Path) -> str:
    """
    Generate a clean numbered Storyboard Contact Sheet showing every shot's Start & End/Mid
    for rapid human review and multimodal AI director analysis.
    """
    if not shots:
        return ""

    cols = min(3, max(1, len(shots)))
    rows = int(math.ceil(len(shots) / cols))
    tile_w, tile_h = 440, 290
    header_h = 38
    pad = 16

    canvas_w = cols * tile_w + (cols + 1) * pad
    canvas_h = rows * tile_h + (rows + 1) * pad
    sheet = Image.new("RGB", (canvas_w, canvas_h), (15, 16, 20))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()

    for idx, shot in enumerate(shots):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (tile_w + pad)
        y0 = pad + r * (tile_h + pad)

        draw.rectangle([x0, y0, x0 + tile_w, y0 + tile_h], fill=(26, 28, 35), outline=(58, 63, 78), width=1)
        label = (
            f"PLAN #{shot['shot_number']:02d}  |  "
            f"{shot['start_sec']:.2f}s -> {shot['end_sec']:.2f}s  ({shot['duration_sec']:.2f}s)"
        )
        draw.text((x0 + 10, y0 + 11), label, fill=(235, 238, 245), font=font)

        mid_rel = shot.get("media", {}).get("mid_frame")
        if mid_rel:
            img_path = project_dir / mid_rel
            if img_path.exists():
                with Image.open(img_path) as im:
                    im_rgb = im.convert("RGB")
                    im_rgb.thumbnail((tile_w - 16, tile_h - header_h - 12))
                    ix = x0 + (tile_w - im_rgb.width) // 2
                    iy = y0 + header_h + (tile_h - header_h - im_rgb.height) // 2
                    sheet.paste(im_rgb, (ix, iy))

    out_file = project_dir / "contact_sheet.jpg"
    sheet.save(out_file, quality=90)
    return out_file.name
