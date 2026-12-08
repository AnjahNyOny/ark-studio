import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from backend.analyzer.pipeline import PROJECTS_DIR, analyze_video_project
from backend.server import app


def _generate_synthetic_three_shot_video(out_mp4: Path, fps: int = 24) -> None:
    """
    Create a 6.5s 640x360 video with 3 distinct textured shots:
      - Shot 1 (0.0s - 2.0s, 48 frames): Dark static grid/circle texture -> 'static'
      - Shot 2 (2.0s - 3.5s, 36 frames): Warm bright textured landscape panning horizontally -> 'pan_right'
      - Shot 3 (3.5s - 6.5s, 72 frames): Cool textured radial grid zooming inward -> 'push_in'
    """
    w, h = 640, 360
    raw_avi = out_mp4.with_suffix(".avi")
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(str(raw_avi), fourcc, float(fps), (w, h))

    rng = np.random.default_rng(42)

    # Shot 1: Static dark low-key architectural grid
    base1 = np.full((h, w, 3), (22, 26, 34), dtype=np.uint8)
    for x in range(0, w, 40):
        cv2.line(base1, (x, 0), (x, h), (55, 62, 75), 2)
    for y in range(0, h, 40):
        cv2.line(base1, (0, y), (w, y), (50, 56, 68), 2)
    cv2.circle(base1, (w // 2, h // 2), 65, (90, 120, 160), -1)
    for _ in range(48):
        writer.write(base1.copy())

    # Shot 2: Horizontal Pan Right (pixels shift left by 6px/frame across a wide panorama)
    pano_w = w + 400
    pano = rng.integers(120, 220, size=(h, pano_w, 3), dtype=np.uint8)
    pano = cv2.GaussianBlur(pano, (9, 9), 0)
    for x in range(0, pano_w, 50):
        cv2.rectangle(pano, (x, 40), (x + 24, h - 40), (40, 140, 245), -1)
    for i in range(36):
        offset = i * 6
        frame2 = pano[:, offset : offset + w]
        writer.write(frame2.copy())

    # Shot 3: Radial Push-In (cropping progressively closer into a large textured canvas)
    big_w, big_h = w * 2, h * 2
    canvas3 = np.full((big_h, big_w, 3), (110, 85, 55), dtype=np.uint8)
    for r in range(30, 550, 28):
        cv2.circle(canvas3, (big_w // 2, big_h // 2), r, (220, 195, 140), 4)
    for angle_deg in range(0, 360, 20):
        rad = np.deg2rad(angle_deg)
        x_end = int(big_w // 2 + 600 * np.cos(rad))
        y_end = int(big_h // 2 + 600 * np.sin(rad))
        cv2.line(canvas3, (big_w // 2, big_h // 2), (x_end, y_end), (190, 160, 110), 3)

    for i in range(72):
        scale = 1.0 - (i * 0.006)  # crops tighter each frame -> outward optical expansion
        crop_w = int(w * scale)
        crop_h = int(h * scale)
        cx, cy = big_w // 2, big_h // 2
        x0 = cx - crop_w // 2
        y0 = cy - crop_h // 2
        cropped = canvas3[y0 : y0 + crop_h, x0 : x0 + crop_w]
        frame3 = cv2.resize(cropped, (w, h), interpolation=cv2.INTER_LINEAR)
        writer.write(frame3)

    writer.release()

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_avi),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            str(out_mp4),
        ],
        check=True,
        capture_output=True,
    )
    raw_avi.unlink(missing_ok=True)


def test_full_video_pipeline_and_api(tmp_path: Path):
    synth_mp4 = tmp_path / "test_three_shots.mp4"
    _generate_synthetic_three_shot_video(synth_mp4)

    project = analyze_video_project(source_path=synth_mp4, project_name="pytest-cineflow-demo")
    slug = project["slug"]
    pdir = PROJECTS_DIR / slug

    try:
        assert project["pacing"]["shot_count"] == 3
        shots = project["shots"]
        assert abs(shots[0]["duration_sec"] - 2.0) < 0.2
        assert abs(shots[1]["duration_sec"] - 1.5) < 0.2
        assert abs(shots[2]["duration_sec"] - 3.0) < 0.2

        # Check optical flow camera motion classifications
        assert shots[0]["camera_motion"] == "static"
        assert shots[1]["camera_motion"] in {"pan_right", "track_lateral"}
        assert shots[2]["camera_motion"] == "push_in"

        # Check extracted keyframes, 6-frame motion filmstrip, clips, and contact sheet
        assert (pdir / "contact_sheet.jpg").exists()
        assert (pdir / shots[0]["media"]["start_frame"]).exists()
        assert (pdir / shots[0]["media"]["filmstrip"]).exists()
        assert (pdir / shots[0]["media"]["clip"]).exists()

        # Verify FastAPI endpoints
        client = TestClient(app)
        assert client.get("/").status_code == 200
        assert "CineFlow Studio" in client.get("/").text

        rules_res = client.get("/api/rules")
        assert rules_res.status_code == 200
        assert "shot_sizes" in rules_res.json()

        guide_res = client.get("/api/flow-guide")
        assert guide_res.status_code == 200
        assert len(guide_res.json()["stages"]) == 7

        assets = client.get("/api/assets").json()["assets"]
        assert len(assets) >= 2
        first_asset_id = assets[0]["id"]
        first_asset_tag = assets[0]["flow_tag"]

        # Apply global casting and confirm Ingredients list + Style Lock update cleanly (with zero raw '@' in prompt)
        cast_res = client.post(
            f"/api/projects/{slug}/casting",
            json={
                "global_asset_ids": [first_asset_id],
                "style_lock_key": "crisp_commercial",
            },
        )
        assert cast_res.status_code == 200
        updated_proj = cast_res.json()
        flow0 = updated_proj["shots"][0]["flow_execution"]
        assert first_asset_tag in flow0["ingredient_tags"]
        assert "@" not in flow0["veo_omni_video_prompt"]
        assert "RED V-Raptor" in flow0["veo_omni_video_prompt"]

        # Patch single shot status
        patch_res = client.patch(
            f"/api/projects/{slug}/shots/1",
            json={"completed_in_flow": True, "shot_size": "ECU"},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["shots"][0]["completed_in_flow"] is True
        assert "macro" in patch_res.json()["shots"][0]["flow_execution"]["veo_omni_video_prompt"].lower()
    finally:
        shutil.rmtree(pdir, ignore_errors=True)
