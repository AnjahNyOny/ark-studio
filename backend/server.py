"""
CineFlow Studio — Local FastAPI Backend Server (http://localhost:8420).
Connects the Dark Cinema Web UI to the video analyzer, Ingredient asset library,
and Google Flow prompt blueprint engine.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.analyzer.pipeline import (
    PROJECTS_DIR,
    STUDIO_ROOT,
    analyze_video_project,
    rebuild_project_recipes,
    save_project,
)
from backend.assets.assets_manager import (
    LIBRARY_DIR,
    create_or_update_asset,
    delete_asset,
    get_assets_map,
    list_assets,
)
from backend.director.flow_prompt_engine import load_cinematography_rules
from backend.director.gemini_vision import enrich_project_with_gemini_api

FRONTEND_DIR = STUDIO_ROOT / "frontend"

app = FastAPI(title="CineFlow Studio API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
(LIBRARY_DIR / "images").mkdir(parents=True, exist_ok=True)

app.mount("/projects", StaticFiles(directory=str(PROJECTS_DIR)), name="projects")
app.mount("/library", StaticFiles(directory=str(LIBRARY_DIR)), name="library")


class UrlAnalyzeRequest(BaseModel):
    url: str
    project_name: str | None = None


class CastingUpdateRequest(BaseModel):
    global_asset_ids: list[str] = []
    style_lock_key: str = "film_35mm_narrative"
    custom_style_lock_prompt: str | None = None


class ShotUpdateRequest(BaseModel):
    shot_size: str | None = None
    camera_angle: str | None = None
    camera_motion: str | None = None
    lighting_profile: str | None = None
    custom_lens: str | None = None
    subject_description: str | None = None
    action_blocking: str | None = None
    environment_notes: str | None = None
    composition_notes: str | None = None
    lighting_custom: str | None = None
    audio_cue: str | None = None
    narrative_why_fr: str | None = None
    has_end_transition: bool | None = None
    end_frame_delta: str | None = None
    assigned_asset_ids: list[str] | None = None
    completed_in_flow: bool | None = None


class VisionEnrichRequest(BaseModel):
    api_key: str | None = None
    model_name: str = "gemini-2.5-flash"


def _load_project_or_404(slug: str) -> dict[str, Any]:
    pfile = PROJECTS_DIR / slug / "project.json"
    if not pfile.exists():
        raise HTTPException(status_code=404, detail=f"Projet '{slug}' introuvable.")
    with open(pfile, "r", encoding="utf-8") as f:
        return json.load(f)


@app.get("/api/rules")
def api_get_rules() -> dict[str, Any]:
    return load_cinematography_rules()


@app.get("/api/flow-guide")
def api_get_flow_guide() -> dict[str, Any]:
    guide_path = STUDIO_ROOT / "knowledge" / "flow_official_guide.json"
    if not guide_path.exists():
        raise HTTPException(status_code=404, detail="Guide officiel Flow introuvable.")
    with open(guide_path, "r", encoding="utf-8") as f:
        return json.load(f)


@app.get("/api/assets")
def api_list_assets() -> dict[str, Any]:
    return {"assets": list_assets()}


@app.post("/api/assets")
async def api_upsert_asset(
    name: str = Form(...),
    category: str = Form(...),
    visual_dna: str = Form(...),
    flow_tag: str = Form(""),
    notes_fr: str = Form(""),
    asset_id: str = Form(""),
    image: UploadFile | None = File(None),
) -> dict[str, Any]:
    img_bytes = await image.read() if image and image.filename else None
    img_name = image.filename if image and image.filename else None
    record = create_or_update_asset(
        name=name,
        category=category,
        visual_dna=visual_dna,
        flow_tag=flow_tag or None,
        notes_fr=notes_fr,
        image_bytes=img_bytes,
        image_filename=img_name,
        asset_id=asset_id or None,
    )
    return {"asset": record}


@app.delete("/api/assets/{asset_id}")
def api_remove_asset(asset_id: str) -> dict[str, Any]:
    ok = delete_asset(asset_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Asset introuvable.")
    return {"deleted": asset_id}


@app.get("/api/projects")
def api_list_projects() -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for pjson in sorted(PROJECTS_DIR.glob("*/project.json"), reverse=True):
        try:
            with open(pjson, "r", encoding="utf-8") as f:
                data = json.load(f)
            shots = data.get("shots", [])
            done_count = sum(1 for s in shots if s.get("completed_in_flow"))
            thumb = shots[0]["media"]["mid_frame"] if shots and shots[0].get("media") else None
            items.append(
                {
                    "slug": data["slug"],
                    "title": data.get("title", data["slug"]),
                    "created_at": data.get("created_at"),
                    "aspect_ratio": data.get("metadata", {}).get("aspect_ratio", "16:9"),
                    "duration_sec": data.get("metadata", {}).get("duration_sec", 0),
                    "shot_count": len(shots),
                    "completed_shots": done_count,
                    "ai_vision_enriched": any(s.get("ai_vision_enriched") for s in shots),
                    "thumbnail": f"/projects/{data['slug']}/{thumb}" if thumb else None,
                }
            )
        except Exception:
            continue
    return {"projects": items}


@app.get("/api/projects/{slug}")
def api_get_project(slug: str) -> dict[str, Any]:
    return _load_project_or_404(slug)


@app.delete("/api/projects/{slug}")
def api_delete_project(slug: str) -> dict[str, Any]:
    pdir = PROJECTS_DIR / slug
    if not pdir.exists():
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    shutil.rmtree(pdir)
    return {"deleted": slug}


@app.post("/api/analyze/upload")
async def api_analyze_upload(
    video: UploadFile = File(...),
    project_name: str = Form(""),
) -> dict[str, Any]:
    suffix = Path(video.filename or "video.mp4").suffix or ".mp4"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await video.read()
        tmp.write(content)
        tmp_path = Path(tmp.name)

    try:
        title = project_name.strip() or Path(video.filename or "Reference").stem
        project_data = analyze_video_project(source_path=tmp_path, project_name=title)
        return project_data
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


@app.post("/api/analyze/url")
def api_analyze_url(req: UrlAnalyzeRequest) -> dict[str, Any]:
    try:
        return analyze_video_project(source_url=req.url.strip(), project_name=req.project_name)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Erreur d'analyse URL : {exc}") from exc


@app.post("/api/projects/{slug}/casting")
def api_update_casting(slug: str, req: CastingUpdateRequest) -> dict[str, Any]:
    project_data = _load_project_or_404(slug)
    rules = load_cinematography_rules()
    preset = rules.get("default_style_locks", {}).get(req.style_lock_key, {})
    style_prompt = (req.custom_style_lock_prompt or "").strip() or preset.get("prompt_suffix")

    project_data["casting"] = {
        "global_asset_ids": req.global_asset_ids,
        "style_lock_key": req.style_lock_key,
        "style_lock_prompt": style_prompt,
    }
    return rebuild_project_recipes(project_data, get_assets_map())


@app.patch("/api/projects/{slug}/shots/{shot_number}")
def api_update_shot(slug: str, shot_number: int, req: ShotUpdateRequest) -> dict[str, Any]:
    project_data = _load_project_or_404(slug)
    shot = next((s for s in project_data["shots"] if int(s["shot_number"]) == shot_number), None)
    if not shot:
        raise HTTPException(status_code=404, detail=f"Plan #{shot_number} introuvable.")

    updates = req.model_dump(exclude_none=True)
    for k, v in updates.items():
        shot[k] = v

    return rebuild_project_recipes(project_data, get_assets_map())


@app.post("/api/projects/{slug}/shots/{shot_number}/flow-render")
async def api_upload_flow_render(
    slug: str,
    shot_number: int,
    clip: UploadFile = File(...),
) -> dict[str, Any]:
    project_data = _load_project_or_404(slug)
    shot = next((s for s in project_data["shots"] if int(s["shot_number"]) == shot_number), None)
    if not shot:
        raise HTTPException(status_code=404, detail=f"Plan #{shot_number} introuvable.")

    renders_dir = PROJECTS_DIR / slug / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(clip.filename or "flow.mp4").suffix.lower() or ".mp4"
    fname = f"flow_shot_{shot_number:03d}{ext}"
    out_path = renders_dir / fname
    out_path.write_bytes(await clip.read())

    shot["rendered_flow_clip"] = f"renders/{fname}"
    shot["completed_in_flow"] = True
    save_project(project_data)
    return project_data


@app.post("/api/projects/{slug}/vision-analyze")
def api_vision_analyze(slug: str, req: VisionEnrichRequest) -> dict[str, Any]:
    project_data = _load_project_or_404(slug)
    project_dir = PROJECTS_DIR / slug
    try:
        enriched = enrich_project_with_gemini_api(
            project_data=project_data,
            project_dir=project_dir,
            api_key=req.api_key,
            model_name=req.model_name,
        )
        return rebuild_project_recipes(enriched, get_assets_map())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erreur API Gemini Vision : {exc}") from exc


# Serve Frontend Static Assets & SPA entrypoint
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "index.html"))
