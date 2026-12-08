def clean_category_name(value):
    """Normalize whitespace without rewriting product archive taxonomy names."""
    return str(value or "").strip()
