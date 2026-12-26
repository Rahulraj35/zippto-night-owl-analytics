"""Single source of truth for Zippto Night Owl visual identity.

Warm editorial print palette (no AI blue, no harsh black, no sterile white).
"""

PALETTE = {
    # User-specified core neutrals
    "bg": "#F7F3EA",            # Warm Cream (main background)
    "bg_sidebar": "#EFE9DD",    # Soft Linen (sidebar / recessed surface)
    "card_bg": "#FFFDF8",       # Off White (cards, inputs, panels)
    "border": "#D5C5B5",        # Soft Beige (borders, hairlines, gridlines)
    "border_subtle": "#E6DCD0", # Light Beige (table row dividers)
    "text": "#39372F",          # Dark Charcoal Brown (primary text)
    "text_card": "#625F55",     # Warm Grey (card copy / labels)
    "text_muted": "#777064",    # Muted Taupe (secondary / captions / axes)

    # Harmonious earthy editorial accents (zero blue)
    "accent": "#B85A2B",        # Burnt Terracotta (Night Owl / primary highlight)
    "accent_dark": "#8F421B",   # Deep Rust (hover / emphasis)
    "accent_soft": "#F3E4DA",   # Pale Terracotta wash
    "sage": "#3E6B5C",          # Forest Sage (Day / positive / control)
    "sage_soft": "#E4ECE8",     # Pale Sage wash
    "crimson": "#9E3A33",       # Brick Crimson (negative margin / risk / loss)
    "crimson_soft": "#F3E1DF",  # Pale Clay Rose wash
    "ochre": "#B88A32",         # Warm Ochre Gold (highlight / neutral accent)
    "ochre_soft": "#F4ECDA",    # Pale Ochre wash
    "plum": "#7B5064",          # Dusty Plum (4th series)
    "olive": "#6D7A43",         # Muted Olive (supporting series)
}

CITY_COLORS = {
    "Bengaluru": "#B85A2B",  # Burnt Terracotta
    "Mumbai": "#3E6B5C",     # Forest Sage
    "Gurugram": "#B88A32",   # Warm Ochre
    "Hyderabad": "#7B5064",  # Dusty Plum
}

DAYPART_COLORS = {
    "Night (00:00–04:00)": "#B85A2B",
    "Day (06:00–24:00)": "#3E6B5C",
    "Night": "#B85A2B",
    "Day": "#3E6B5C",
}

EXPERIMENT_COLORS = {
    "free_delivery": "#B85A2B",
    "control": "#3E6B5C",
    "Free Delivery": "#B85A2B",
    "Control": "#3E6B5C",
}

HOUR_BAND_ORDER = [
    "Night (00–04)",
    "Morning (06–12)",
    "Afternoon (12–17)",
    "Evening Peak (17–22)",
    "Late Evening (22–24)",
]

HOUR_BAND_COLORS = {
    "Night (00–04)": "#B85A2B",
    "Morning (06–12)": "#B88A32",
    "Afternoon (12–17)": "#6D7A43",
    "Evening Peak (17–22)": "#3E6B5C",
    "Late Evening (22–24)": "#7B5064",
}

FONT_SERIF = "Georgia, 'Times New Roman', serif"
FONT_SANS = "'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, sans-serif"
FONT_MONO = "Consolas, 'Courier New', monospace"


def format_inr(value: float, decimals: int = 0, show_sign: bool = False) -> str:
    """Format INR with Indian numbering system (lakhs/crores)."""
    if value is None:
        return "—"
    neg = value < 0
    val = abs(value)
    if decimals > 0:
        formatted = f"{val:,.{decimals}f}"
        int_part, dec_part = formatted.split(".")
        int_part = int_part.replace(",", "")
    else:
        int_part = f"{round(val):d}"
        dec_part = ""

    if len(int_part) > 3:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        int_part = ",".join(groups) + "," + last3

    num = f"{int_part}.{dec_part}" if decimals > 0 else int_part
    sign = "-" if neg else ("+" if show_sign and val > 0 else "")
    return f"{sign}₹{num}"


def format_inr_compact(value: float, decimals: int = 2) -> str:
    """Format INR in crores (Cr) or lakhs (L)."""
    if value is None:
        return "—"
    neg = "-" if value < 0 else ""
    av = abs(value)
    if av >= 1e7:
        return f"{neg}₹{av / 1e7:.{decimals}f} Cr"
    if av >= 1e5:
        return f"{neg}₹{av / 1e5:.{decimals}f} L"
    if av >= 1e3:
        return f"{neg}₹{av / 1e3:.1f}k"
    return f"{neg}₹{av:.0f}"
