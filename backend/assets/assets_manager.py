"""
Persistent Asset / Ingredient Library Manager for Google Flow continuity.
Stores Characters, Locations, Props, and custom Style Locks under library/.
"""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

STUDIO_ROOT = Path(__file__).resolve().parents[2]
LIBRARY_DIR = STUDIO_ROOT / "library"
ASSETS_JSON = LIBRARY_DIR / "assets.json"
IMAGES_DIR = LIBRARY_DIR / "images"


DEFAULT_STARTER_ASSETS: list[dict[str, Any]] = [
    {
        "id": "char-starter-hero",
        "name": "Kael (Exemple Héros)",
        "category": "character",
        "flow_tag": "@Kael",
        "visual_dna": (
            "30-year-old man with sharp cheekbones, short tousled dark hair, subtle stubble, "
            "wearing a weathered charcoal waxed-canvas jacket over a muted olive henley shirt"
        ),
        "notes_fr": "Exemple de personnage — remplace-le ou crée tes propres personnages avec leur photo de référence.",
        "image_url": None,
    },
    {
        "id": "loc-starter-studio",
        "name": "Atelier Brutaliste Nuit (Exemple Décor)",
        "category": "location",
        "flow_tag": "@Brutalist_Loft",
        "visual_dna": (
            "raw board-formed concrete loft with tall industrial steel-framed rain-streaked windows, "
            "warm tungsten desk lamp on a dark oak workbench, subtle atmospheric dust"
        ),
        "notes_fr": "Exemple de décor — glisse la photo de ton décor comme Ingredient dans Google Flow.",
        "image_url": None,
    },
]


def _ensure_library() -> None:
    LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    if not ASSETS_JSON.exists():
        with open(ASSETS_JSON, "w", encoding="utf-8") as f:
            json.dump({"assets": DEFAULT_STARTER_ASSETS}, f, ensure_ascii=False, indent=2)


def make_flow_tag(name: str, explicit_tag: str | None = None) -> str:
    raw = (explicit_tag or name or "Ingredient").strip()
    if raw.startswith("@"):
        raw = raw[1:]
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw).strip("_")
    return f"@{cleaned or 'Ingredient'}"


def list_assets() -> list[dict[str, Any]]:
    _ensure_library()
    with open(ASSETS_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("assets", [])


def get_assets_map() -> dict[str, dict[str, Any]]:
    return {a["id"]: a for a in list_assets()}


def save_assets_list(assets: list[dict[str, Any]]) -> None:
    _ensure_library()
    with open(ASSETS_JSON, "w", encoding="utf-8") as f:
        json.dump({"assets": assets}, f, ensure_ascii=False, indent=2)


def create_or_update_asset(
    name: str,
    category: str,
    visual_dna: str,
    flow_tag: str | None = None,
    notes_fr: str = "",
    image_bytes: bytes | None = None,
    image_filename: str | None = None,
    asset_id: str | None = None,
) -> dict[str, Any]:
    assets = list_assets()
    aid = asset_id or f"{category[:4]}-{uuid.uuid4().hex[:8]}"
    existing = next((a for a in assets if a["id"] == aid), None)

    image_url = existing.get("image_url") if existing else None
    if image_bytes and image_filename:
        ext = Path(image_filename).suffix.lower() or ".jpg"
        saved_name = f"{aid}{ext}"
        out_img = IMAGES_DIR / saved_name
        out_img.write_bytes(image_bytes)
        image_url = f"/library/images/{saved_name}"

    record = {
        "id": aid,
        "name": name.strip(),
        "category": category.strip().lower(),
        "flow_tag": make_flow_tag(name, flow_tag),
        "visual_dna": visual_dna.strip(),
        "notes_fr": notes_fr.strip(),
        "image_url": image_url,
    }

    if existing:
        idx = assets.index(existing)
        assets[idx] = record
    else:
        assets.append(record)

    save_assets_list(assets)
    return record


def delete_asset(asset_id: str) -> bool:
    assets = list_assets()
    target = next((a for a in assets if a["id"] == asset_id), None)
    if not target:
        return False

    img_url = target.get("image_url")
    if img_url and img_url.startswith("/library/images/"):
        img_file = IMAGES_DIR / Path(img_url).name
        if img_file.exists():
            img_file.unlink()

    assets = [a for a in assets if a["id"] != asset_id]
    save_assets_list(assets)
    return True


def import_asset_image_from_path(asset_id: str, src_image: Path) -> str:
    _ensure_library()
    ext = src_image.suffix.lower() or ".jpg"
    saved_name = f"{asset_id}{ext}"
    shutil.copy2(src_image, IMAGES_DIR / saved_name)
    return f"/library/images/{saved_name}"
