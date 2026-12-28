"""Configuration migration from legacy v1/v2 dictionaries to v3 (voice-first)."""

from __future__ import annotations

from typing import Any

from avd.config.models import CONFIG_VERSION


def migrate_config(data: dict[str, Any]) -> dict[str, Any]:
    """Upgrade a legacy configuration mapping to the current schema.

    v1: flat VIDEO_CONFIG / VOLC_CONFIG / NGINX_CONFIG / COMIC_STYLES
    v2: ``scheduling`` with fixed 4/5-second duration solving
    v3: ``timeline`` with voice-first derivation, three peer sources, PVK kernel
    """
    out = dict(data)
    version = int(out.get("config_version", 1))
    out.setdefault("name", "migrated")

    if version < 2:
        video = out.pop("VIDEO_CONFIG", {}) or {}
        volc = out.pop("VOLC_CONFIG", {}) or {}
        nginx = out.pop("NGINX_CONFIG", {}) or {}
        out.pop("COMIC_STYLES", None)
        out.pop("AGENT_CONFIG", None)

        out.setdefault("tags", {})
        out["tags"]["legacy_target_total_sec"] = video.get("target_total_duration", 30)
        out["tags"]["legacy_allowed_shot_sec"] = list(video.get("segment_duration_options", [4, 5]))
        if nginx.get("local_image_dir"):
            out["tags"]["legacy_nginx_image_dir"] = nginx["local_image_dir"]

        render = out.setdefault("render", {})
        render.setdefault("background", "#000000")

        compose = out.setdefault("compose", {})
        if video.get("force_no_audio"):
            compose["audio_codec"] = "none"

        storage = out.setdefault("storage", {})
        storage.setdefault("output_dir", video.get("output_dir", "output"))

        backends = out.setdefault("backends", {})
        if volc.get("api_key"):
            backends["provider"] = "ark"
        backends.setdefault("api_base", volc.get("chat_api_base"))
        backends.setdefault("chat_model", volc.get("chat_model"))
        backends.setdefault("image_model", volc.get("text_to_image_model"))
        backends.setdefault("video_model", volc.get("video_model"))
        version = 2

    if version < 3:
        # Drop the obsolete fixed-duration solver entirely; keep its parameters
        # only as provenance tags so nothing silently constrains the new timeline.
        legacy_scheduling = out.pop("scheduling", None)
        if legacy_scheduling:
            out.setdefault("tags", {}).setdefault("legacy_scheduling", legacy_scheduling)
        out.setdefault("timeline", {})
        out.setdefault("sources", {})
        out.setdefault("pvk", {})
        out["config_version"] = CONFIG_VERSION

    return out
