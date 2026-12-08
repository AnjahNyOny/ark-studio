"""
Optical flow camera movement classifier, lighting/contrast profiler,
color palette extractor, and baseline shot framing estimator.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image


def classify_camera_motion(video_path: Path, start_sec: float, end_sec: float) -> dict[str, Any]:
    """
    Measure dense optical flow on the outer border ring of the frame across ~10 sampled
    intervals within [start_sec, end_sec] to classify real camera movement vs static tripod.
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {"camera_motion": "static", "motion_confidence": 0.5, "metrics": {}}

    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    start_f = max(0, int(round(start_sec * fps)) + 1)
    end_f = max(start_f + 2, int(round(end_sec * fps)) - 1)
    span = max(2, end_f - start_f)

    sample_count = min(12, span)
    frame_indices = np.linspace(start_f, end_f - 1, num=sample_count, dtype=int)

    grays: list[np.ndarray] = []
    target_w = 320
    for f_idx in frame_indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(f_idx))
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        h, w = frame.shape[:2]
        scale = target_w / max(1, w)
        small = cv2.resize(frame, (target_w, max(32, int(round(h * scale)))))
        grays.append(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
    cap.release()

    if len(grays) < 2:
        return {"camera_motion": "static", "motion_confidence": 0.5, "metrics": {}}

    h, w = grays[0].shape
    # Outer 25% border mask isolates background/environment from centered moving subjects
    border_mask = np.ones((h, w), dtype=bool)
    y1, y2 = int(h * 0.25), int(h * 0.75)
    x1, x2 = int(w * 0.25), int(w * 0.75)
    border_mask[y1:y2, x1:x2] = False

    # Unit radial vectors from image center for push-in / pull-out detection
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = w / 2.0, h / 2.0
    rx = xx - cx
    ry = yy - cy
    rnorm = np.hypot(rx, ry) + 1e-6
    ux = rx / rnorm
    uy = ry / rnorm

    dxs: list[float] = []
    dys: list[float] = []
    mags: list[float] = []
    radials: list[float] = []
    parallax_ratios: list[float] = []

    for prev_g, next_g in zip(grays[:-1], grays[1:]):
        flow = cv2.calcOpticalFlowFarneback(
            prev_g,
            next_g,
            None,
            pyr_scale=0.5,
            levels=3,
            winsize=15,
            iterations=3,
            poly_n=5,
            poly_sigma=1.2,
            flags=0,
        )
        fx = flow[..., 0]
        fy = flow[..., 1]

        b_fx = fx[border_mask]
        b_fy = fy[border_mask]
        b_mag = np.hypot(b_fx, b_fy)

        dxs.append(float(np.median(b_fx)))
        dys.append(float(np.median(b_fy)))
        mags.append(float(np.median(b_mag)))

        rad_proj = (fx * ux + fy * uy)[border_mask]
        radials.append(float(np.median(rad_proj)))

        # Compare bottom/foreground speed vs top/background speed for physical tracking parallax
        bottom_speed = float(np.median(np.hypot(fx[int(h * 0.75):, :], fy[int(h * 0.75):, :])))
        top_speed = float(np.median(np.hypot(fx[: int(h * 0.25), :], fy[: int(h * 0.25), :]))) + 1e-3
        parallax_ratios.append(bottom_speed / top_speed)

    med_mag = float(np.median(mags))
    mean_dx = float(np.mean(dxs))
    mean_dy = float(np.mean(dys))
    mean_radial = float(np.mean(radials))
    std_dir = float(np.std(dxs) + np.std(dys))
    med_parallax = float(np.median(parallax_ratios))

    net_drift = float(np.hypot(mean_dx, mean_dy))

    # Decision tree tuned on 320px width optical displacement
    if med_mag < 0.45 and abs(mean_radial) < 0.30:
        motion = "static"
        conf = 0.92
    elif abs(mean_radial) > 0.42 and abs(mean_radial) > net_drift * 0.85:
        motion = "push_in" if mean_radial > 0 else "pull_out"
        conf = 0.85
    elif net_drift < 0.35 and std_dir > 0.65:
        motion = "handheld"
        conf = 0.78
    elif abs(mean_dx) >= abs(mean_dy) * 1.25:
        if med_parallax > 1.75 and abs(mean_dx) > 0.8:
            motion = "track_lateral"
        else:
            # Pixels moving left (mean_dx < 0) means camera pans right
            motion = "pan_right" if mean_dx < 0 else "pan_left"
        conf = 0.84
    elif abs(mean_dy) > abs(mean_dx) * 1.15:
        # Pixels moving down (mean_dy > 0) means camera tilts up
        motion = "tilt_up" if mean_dy > 0 else "tilt_down"
        conf = 0.82
    else:
        motion = "handheld" if std_dir > 0.55 else "static"
        conf = 0.70

    return {
        "camera_motion": motion,
        "motion_confidence": round(conf, 2),
        "metrics": {
            "median_border_speed_px": round(med_mag, 3),
            "mean_dx_px": round(mean_dx, 3),
            "mean_dy_px": round(mean_dy, 3),
            "radial_divergence_px": round(mean_radial, 3),
            "jitter_index": round(std_dir, 3),
            "parallax_ratio": round(med_parallax, 2),
        },
    }


def analyze_frame_optics_and_color(image_path: Path) -> dict[str, Any]:
    """
    Extract dominant hex color palette, warm/cool temperature, lighting contrast profile,
    and sharpness distribution (center vs edges depth-of-field cue to estimate baseline shot size).
    """
    if not image_path.exists():
        return {
            "color_palette": ["#1f242d", "#5c677d", "#c8b89a"],
            "temperature": "neutral",
            "lighting_profile": "balanced",
            "estimated_shot_size": "MS",
        }

    with Image.open(image_path) as im:
        rgb = im.convert("RGB")
        small = rgb.resize((160, 90))
        arr = np.asarray(small, dtype=np.float32)

        # Luminance & contrast
        lum = 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]
        mean_lum = float(np.mean(lum))
        p10 = float(np.percentile(lum, 10))
        p90 = float(np.percentile(lum, 90))
        dark_ratio = float(np.mean(lum < 55.0))

        # Saturation check for neon/practicals in dark scenes
        hsv = cv2.cvtColor(arr.astype(np.uint8), cv2.COLOR_RGB2HSV)
        bright_sat = float(np.percentile(hsv[..., 1][lum > 130], 75)) if np.any(lum > 130) else 0.0

        if mean_lum < 78 or dark_ratio > 0.52:
            lighting = "neon_practicals" if bright_sat > 135 else "low_key"
        elif mean_lum > 172 and dark_ratio < 0.12:
            lighting = "high_key"
        else:
            lighting = "balanced"

        # Color temperature (Red minus Blue dominance)
        rb_diff = float(np.mean(arr[..., 0]) - np.mean(arr[..., 2]))
        if rb_diff > 14:
            temperature = "warm"
        elif rb_diff < -12:
            temperature = "cool"
        else:
            temperature = "neutral"

        # Dominant 4-color hex palette
        quant = small.quantize(colors=4, method=Image.Quantize.MEDIANCUT)
        raw_pal = quant.getpalette()[:12]
        hex_colors: list[str] = []
        for i in range(0, len(raw_pal), 3):
            r_c, g_c, b_c = raw_pal[i : i + 3]
            hex_colors.append(f"#{r_c:02x}{g_c:02x}{b_c:02x}")

        # Center-to-border Laplacian sharpness ratio (shallow DoF bokeh detector -> CU/MCU vs WS)
        gray = cv2.cvtColor(arr.astype(np.uint8), cv2.COLOR_RGB2GRAY)
        lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F))
        h, w = gray.shape
        center_sharp = float(np.mean(lap[int(h * 0.25) : int(h * 0.75), int(w * 0.25) : int(w * 0.75)])) + 1e-3
        border_mask = np.ones((h, w), dtype=bool)
        border_mask[int(h * 0.25) : int(h * 0.75), int(w * 0.25) : int(w * 0.75)] = False
        border_sharp = float(np.mean(lap[border_mask])) + 1e-3
        dof_ratio = center_sharp / border_sharp

        if dof_ratio > 2.2:
            est_size = "CU"
        elif dof_ratio > 1.45:
            est_size = "MCU"
        elif border_sharp > 14.0:
            est_size = "WS"
        else:
            est_size = "MS"

    return {
        "color_palette": hex_colors,
        "temperature": temperature,
        "lighting_profile": lighting,
        "mean_luminance": round(mean_lum, 1),
        "contrast_spread": round(p90 - p10, 1),
        "dof_sharpness_ratio": round(dof_ratio, 2),
        "estimated_shot_size": est_size,
    }
