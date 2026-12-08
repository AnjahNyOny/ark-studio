"""
Optional 1-click Gemini Multimodal Vision Director Analyzer.
When GEMINI_API_KEY is available (either via env var or passed from the Studio UI),
inspects each shot's keyframes to extract exact framing, camera angle, lens, physical blocking,
composition, lighting, and narrative role.
(Note: Antigravity itself also performs this exact enrichment for free via the cineflow-director skill!)
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

import httpx


VISION_SYSTEM_PROMPT = """You are a world-class Hollywood Director of Photography (DoP) and Google Flow / Veo 3.1 specialist.
Analyze the provided Start and End keyframes of each shot from a reference film/video.
Return ONLY valid JSON matching this exact schema:
{
  "director_notes_fr": "Synthèse en français du style visuel, de la mise en scène et du rythme global de la séquence.",
  "shots": [
    {
      "shot_number": 1,
      "shot_size": "EWS|WS|MWS|MS|MCU|CU|ECU|OTS|POV",
      "camera_angle": "eye_level|low_angle|high_angle|top_down|dutch_angle|worm_eye",
      "custom_lens": "e.g. 35mm anamorphic prime, shallow depth of field, soft oval bokeh",
      "subject_description": "Neutral physical description of who/what is framed (in English)",
      "action_blocking": "Precise physical blocking & micro-acting happening between Start and End frame (in English, NO generic 'walking', describe weight, gaze, inertia, hands, posture)",
      "environment_notes": "Spatial depth, foreground/midground/background elements (in English)",
      "composition_notes": "Framing geometry: rule of thirds, dirty-frame foreground obstruction, leading lines, headroom (in English)",
      "lighting_custom": "Exact lighting direction, key-to-fill contrast ratio, practical lights, rim light, atmospheric haze (in English)",
      "audio_cue": "Specific synchronous foley and ambient room tone for Veo native audio (in English)",
      "has_end_transition": false,
      "end_frame_delta": "If Start and End frames differ significantly in framing/pose, describe the terminal frame state in English, else empty string",
      "narrative_why_fr": "Explication pédagogique en français : pourquoi le réalisateur a choisi ce plan et comment il donne un rendu pro."
    }
  ]
}
Never use generic AI buzzwords (8k, masterpiece, hyperrealistic, epic, stunning)."""


def _encode_jpg_b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def enrich_project_with_gemini_api(
    project_data: dict[str, Any],
    project_dir: Path,
    api_key: str | None = None,
    model_name: str = "gemini-2.5-flash",
) -> dict[str, Any]:
    key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise ValueError(
            "Aucune clé GEMINI_API_KEY fournie. Tu peux simplement demander à Antigravity dans le chat : "
            f"'Enrichis le projet {project_data['slug']}' (100% gratuit via le skill cineflow-director) "
            "ou renseigner une clé Gemini dans l'interface."
        )

    parts: list[dict[str, Any]] = [
        {"text": VISION_SYSTEM_PROMPT},
        {
            "text": (
                f"Video total duration: {project_data['metadata']['duration_sec']}s, "
                f"Aspect Ratio: {project_data['metadata']['aspect_ratio']}, "
                f"Shot count: {len(project_data['shots'])}."
            )
        },
    ]

    # Attach Contact Sheet + Start/End frames (capped at 20 shots per batch for payload safety)
    for shot in project_data["shots"][:20]:
        n = shot["shot_number"]
        parts.append(
            {
                "text": (
                    f"--- SHOT #{n} ({shot['start_sec']}s to {shot['end_sec']}s, "
                    f"duration={shot['duration_sec']}s, optical_flow_motion={shot['camera_motion']}) ---"
                )
            }
        )
        for frame_key in ("start_frame", "end_frame"):
            rel = shot.get("media", {}).get(frame_key)
            if rel and (project_dir / rel).exists():
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": _encode_jpg_b64(project_dir / rel),
                        }
                    }
                )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={key}"
    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.25},
    }

    with httpx.Client(timeout=120.0) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        body = resp.json()

    raw_text = body["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(raw_text)

    if parsed.get("director_notes_fr"):
        project_data["director_notes_fr"] = parsed["director_notes_fr"]

    updates_by_num = {int(s["shot_number"]): s for s in parsed.get("shots", []) if "shot_number" in s}
    for shot in project_data["shots"]:
        upd = updates_by_num.get(int(shot["shot_number"]))
        if not upd:
            continue
        for field in (
            "shot_size",
            "camera_angle",
            "custom_lens",
            "subject_description",
            "action_blocking",
            "environment_notes",
            "composition_notes",
            "lighting_custom",
            "audio_cue",
            "has_end_transition",
            "end_frame_delta",
            "narrative_why_fr",
        ):
            if upd.get(field) not in (None, ""):
                shot[field] = upd[field]
        shot["ai_vision_enriched"] = True

    return project_data
