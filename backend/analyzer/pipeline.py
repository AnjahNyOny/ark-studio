"""
End-to-end technical analysis pipeline for a reference video.
Can be run both from the FastAPI backend and directly from CLI / Antigravity Skill.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from backend.analyzer.ingest import ingest_local_file, ingest_url, probe_video_metadata, slugify
from backend.analyzer.motion_optics import analyze_frame_optics_and_color, classify_camera_motion
from backend.analyzer.shot_detector import (
    build_contact_sheet,
    compute_pacing_profile,
    detect_shots,
    extract_shot_media,
)
from backend.director.flow_prompt_engine import build_shot_flow_recipe

STUDIO_ROOT = Path(__file__).resolve().parents[2]
PROJECTS_DIR = STUDIO_ROOT / "projects"


def analyze_video_project(
    source_path: Path | None = None,
    source_url: str | None = None,
    project_name: str | None = None,
    mapped_assets: list[dict[str, Any]] | None = None,
    style_lock_prompt: str | None = None,
) -> dict[str, Any]:
    """
    Run full technical decomposition on a local video or URL and build an initial
    Flow Blueprint JSON saved under projects/<slug>/project.json.
    """
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    raw_title = project_name or (source_path.stem if source_path else "reference-video")
    base_slug = slugify(raw_title)
    slug = base_slug
    counter = 2
    while (PROJECTS_DIR / slug / "project.json").exists() and project_name is None:
        slug = f"{base_slug}-{counter}"
        counter += 1

    project_dir = PROJECTS_DIR / slug
    project_dir.mkdir(parents=True, exist_ok=True)

    if source_url:
        video_file = ingest_url(source_url, project_dir)
    elif source_path:
        video_file = ingest_local_file(source_path, project_dir)
    else:
        raise ValueError("Il faut fournir soit un fichier vidéo local, soit une URL.")

    metadata = probe_video_metadata(video_file)
    shots = detect_shots(video_file, duration_sec=metadata["duration_sec"], fps=metadata["fps"])
    pacing = compute_pacing_profile(shots, total_duration=metadata["duration_sec"])
    shots = extract_shot_media(video_file, shots, project_dir)
    contact_sheet = build_contact_sheet(shots, project_dir)

    enriched_shots: list[dict[str, Any]] = []
    for shot in shots:
        motion_info = classify_camera_motion(video_file, shot["start_sec"], shot["end_sec"])
        mid_frame_path = project_dir / shot["media"]["mid_frame"]
        optics_info = analyze_frame_optics_and_color(mid_frame_path)

        shot_record: dict[str, Any] = {
            **shot,
            "shot_size": optics_info["estimated_shot_size"],
            "camera_angle": "eye_level",
            "camera_motion": motion_info["camera_motion"],
            "motion_confidence": motion_info["motion_confidence"],
            "motion_metrics": motion_info["metrics"],
            "lighting_profile": optics_info["lighting_profile"],
            "color_palette": optics_info["color_palette"],
            "temperature": optics_info["temperature"],
            "dof_sharpness_ratio": optics_info["dof_sharpness_ratio"],
            "subject_description": "The main character",
            "action_blocking": (
                "holds grounded physical posture with subtle natural movement inside the frame"
                if motion_info["camera_motion"] == "static"
                else "moves purposefully through the space with authentic weight and momentum"
            ),
            "environment_notes": "in the scene's primary architectural setting with dimensional depth",
            "composition_notes": "intentional cinematic framing with clear foreground-background separation",
            "audio_cue": "Authentic environmental ambience and subtle physical foley matching the movement",
            "narrative_why_fr": "",
            "ai_vision_enriched": False,
            "completed_in_flow": False,
            "rendered_flow_clip": None,
        }

        recipe = build_shot_flow_recipe(
            shot_data=shot_record,
            mapped_assets=mapped_assets,
            style_lock_prompt=style_lock_prompt,
            aspect_ratio=metadata["aspect_ratio"],
        )
        shot_record["cinematography_summary_fr"] = recipe["cinematography_summary_fr"]
        shot_record["flow_execution"] = recipe["flow_execution"]
        enriched_shots.append(shot_record)

    project_data = {
        "slug": slug,
        "title": project_name or raw_title,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source_video": video_file.name,
        "source_url": source_url,
        "contact_sheet": contact_sheet,
        "metadata": metadata,
        "pacing": pacing,
        "casting": {
            "global_asset_ids": [a["id"] for a in (mapped_assets or []) if "id" in a],
            "style_lock_key": "film_35mm_narrative",
            "style_lock_prompt": style_lock_prompt,
        },
        "director_notes_fr": (
            f"Séquence de {pacing['shot_count']} plans ({metadata['duration_sec']}s, format {metadata['aspect_ratio']}). "
            f"{pacing['tempo_label_fr']} — durée moyenne {pacing['average_shot_length_sec']}s/plan."
        ),
        "shots": enriched_shots,
    }

    save_project(project_data)
    return project_data


def save_project(project_data: dict[str, Any]) -> Path:
    slug = project_data["slug"]
    out_path = PROJECTS_DIR / slug / "project.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(project_data, f, ensure_ascii=False, indent=2)
    return out_path


def rebuild_project_recipes(
    project_data: dict[str, Any],
    all_assets_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """
    Recompute every shot's Google Flow prompts & Ingredients whenever the user changes
    their Asset Casting, Style Lock, or edits a shot's framing/action!
    """
    aspect_ratio = project_data.get("metadata", {}).get("aspect_ratio", "16:9")
    casting = project_data.get("casting", {})
    global_ids = casting.get("global_asset_ids", [])
    style_prompt = casting.get("style_lock_prompt")

    for shot in project_data.get("shots", []):
        shot_asset_ids = shot.get("assigned_asset_ids")
        active_ids = shot_asset_ids if shot_asset_ids is not None else global_ids
        mapped_assets = [all_assets_by_id[aid] for aid in active_ids if aid in all_assets_by_id]

        recipe = build_shot_flow_recipe(
            shot_data=shot,
            mapped_assets=mapped_assets,
            style_lock_prompt=style_prompt,
            aspect_ratio=aspect_ratio,
        )
        shot["cinematography_summary_fr"] = recipe["cinematography_summary_fr"]
        shot["flow_execution"] = recipe["flow_execution"]

    save_project(project_data)
    return project_data


def main() -> None:
    parser = argparse.ArgumentParser(description="CineFlow Studio — Analyseur Vidéo CLI")
    parser.add_argument("--file", type=str, help="Chemin vers une vidéo locale (.mp4, .mov, etc.)")
    parser.add_argument("--url", type=str, help="URL vidéo (YouTube, TikTok, Instagram, etc.)")
    parser.add_argument("--name", type=str, help="Nom du projet")
    args = parser.parse_args()

    src_path = Path(args.file).expanduser().resolve() if args.file else None
    result = analyze_video_project(source_path=src_path, source_url=args.url, project_name=args.name)
    print(
        json.dumps(
            {
                "slug": result["slug"],
                "project_dir": str(PROJECTS_DIR / result["slug"]),
                "shot_count": result["pacing"]["shot_count"],
                "average_shot_length_sec": result["pacing"]["average_shot_length_sec"],
                "contact_sheet": str(PROJECTS_DIR / result["slug"] / result["contact_sheet"]),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
