def normalize_version_label(value):
    """Keep the version body intact and ensure an idempotent uppercase V prefix."""
    label = str(value or "").strip()
    if not label:
        return ""
    return f"V{label[1:]}" if label.startswith(("V", "v")) else f"V{label}"
