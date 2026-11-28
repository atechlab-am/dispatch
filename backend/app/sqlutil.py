"""Small SQL helpers shared by routers."""


def contains(column, text: str):
    """Case-insensitive substring match with LIKE wildcards in `text` treated literally,
    so searching for "100%" or "a_b" matches those characters rather than everything."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.ilike(f"%{escaped}%", escape="\\")
