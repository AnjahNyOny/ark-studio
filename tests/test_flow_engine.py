from backend.director.flow_prompt_engine import (
    build_shot_flow_recipe,
    compute_trim_instruction,
    sanitize_anti_ai_buzzwords,
    upgrade_weak_action,
)


def test_anti_ai_buzzword_removal():
    dirty = "Epic cinematic 8k hyperrealistic shot of a man @Hero_Tag, masterpiece, stunning lighting"
    clean = sanitize_anti_ai_buzzwords(dirty)
    lowered = clean.lower()
    for banned in ("8k", "hyperrealistic", "masterpiece", "epic cinematic", "stunning", "@hero_tag"):
        assert banned not in lowered
    assert "shot of a man" in lowered


def test_weak_walk_action_upgraded():
    upgraded = upgrade_weak_action("walking")
    assert "body-weight transfer" in upgraded
    assert "inertia" in upgraded


def test_trim_instruction_fast_cut():
    trim = compute_trim_instruction(1.6)
    assert trim["flow_clip_seconds"] == 4
    assert trim["recommended_in_sec"] == 0.5
    assert trim["recommended_out_sec"] == 2.1
    assert "1.60s" in trim["instruction_fr"]


def test_flow_recipe_tracks_ingredients_without_raw_at_tags_or_dna_bleed():
    shot = {
        "shot_number": 2,
        "duration_sec": 1.8,
        "shot_size": "OTS",
        "camera_angle": "low_angle",
        "camera_motion": "static",
        "lighting_profile": "low_key",
        "action_blocking": "walking",
        "composition_notes": "dark blurred foreground shoulder on right third",
        "audio_cue": "rain hitting wet concrete",
    }
    assets = [
        {
            "id": "c1",
            "name": "Kael",
            "category": "character",
            "flow_tag": "@Kael",
            "visual_dna": "30yo man in dark waxed jacket",
        },
        {
            "id": "l1",
            "name": "Alley",
            "category": "location",
            "flow_tag": "@Neon_Alley",
            "visual_dna": "narrow rain-slicked concrete alley",
        },
    ]

    recipe = build_shot_flow_recipe(shot, mapped_assets=assets, aspect_ratio="16:9")
    flow = recipe["flow_execution"]

    assert "Ingrédients" in flow["recommended_mode"]
    assert "Omni 1.2 Flash" in flow["recommended_model"]
    assert flow["flow_camera_control"] == "Static / None"
    # Ingredients are listed cleanly for Flow's '@' picker popup
    assert flow["ingredient_tags"] == ["@Kael", "@Neon_Alley"]
    # Copyable prompts contain NO literal '@' text and NO redundant DNA dump
    assert "@" not in flow["veo_omni_video_prompt"]
    assert "@" not in flow["start_frame_image_prompt"]
    assert "30yo man in dark waxed jacket" not in flow["start_frame_image_prompt"]
    assert "Static locked-off tripod" in flow["veo_omni_video_prompt"]
    assert "body-weight transfer" in flow["veo_omni_video_prompt"]
