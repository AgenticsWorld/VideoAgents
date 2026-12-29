"""Read settings written before the built-in engine and account provider were renamed."""

LEGACY_ENGINES = ("deepagents", "agentics")


def engine_id(value):
    return "videoagents" if value in LEGACY_ENGINES else value


def provider_id(value):
    return "videoagents" if value == "agentics" else value


def migrate_selection(section):
    """Only touch known selection fields. Model IDs, profile names and keys are user data."""
    if isinstance(section, dict):
        if "engine" in section:
            section["engine"] = engine_id(section["engine"])
        if section.get("provider") == "agentics":
            section["provider"] = "videoagents"
    return section


def migrate_generation(config: dict) -> dict:
    for key in LEGACY_ENGINES:
        if key in config:
            config.setdefault("videoagents", config.pop(key))
    for kind in ("videoagents", "image", "video", "music", "tts", "digital_human", "upscale", "moderation"):
        section = migrate_selection(config.get(kind))
        if isinstance(section, dict) and "agentics" in section:
            section.setdefault("videoagents", section.pop("agentics"))
    return config


def migrate_state(state: dict) -> dict:
    for key in ("global_model", "ui_prefs"):
        prefs = migrate_selection(state.get(key))
        if isinstance(prefs, dict) and prefs.get("engine") == "videoagents" and prefs.get("model") == "agentics":
            prefs["model"] = "videoagents"  # older menus stored the channel here
    migrate_selection(state.get("sketch_model"))
    for key in ("image_model_prefs", "nsfw"):
        group = state.get(key)
        if isinstance(group, dict):
            for selection in group.values():
                migrate_selection(selection)
    # Keep resume IDs and the corresponding memory budget under the same engine key.
    for key in ("sessions", "studio_memory_bytes"):
        entries = state.get(key)
        if isinstance(entries, dict):
            for old in list(entries):
                engine, sep, suffix = old.partition("::")
                if sep and engine in LEGACY_ENGINES:
                    entries.setdefault("videoagents::" + suffix, entries.pop(old))
    return state
