"""Ready-made themes. Each one is a complete palette plus fonts; choosing it in the admin fills in
every colour field, which can then be adjusted one by one."""

COLOR_FIELDS = (
    "base_100", "base_200", "base_300", "text_color", "neutral_color",
    "primary_color", "secondary_color", "accent_color",
    "info_color", "success_color", "warning_color", "error_color",
)  # fmt: skip


def _t(label, mode, heading, body, *colors):
    return {"label": label, "mode": mode, "heading_font": heading, "body_font": body,
            "colors": dict(zip(COLOR_FIELDS, colors, strict=True))}  # fmt: skip


# Order: label, mode, heading font, body font, then base-100/200/300, text, neutral,
# primary, secondary, accent, info, success, warning, error.
PRESETS = {
    "IRBS_LIGHT": _t("IRBS Teal (light)", "LIGHT", "SERIF", "SYSTEM",
                     "#fdfcf9", "#f6f3ed", "#e5e1d7", "#142226", "#142a31",
                     "#005455", "#aa5910", "#584ea8", "#02629c", "#15632f", "#905d00", "#a21921"),
    "IRBS_DARK": _t("IRBS Teal (dark)", "DARK", "SERIF", "SYSTEM",
                    "#131c1f", "#0c1518", "#1e2b30", "#e7e4dd", "#040f13",
                    "#49b8b8", "#e29858", "#a3a0f3", "#6dabdf", "#62bb78", "#e9b452", "#f2716a"),
    "OCEAN": _t("Ocean Blue (light)", "LIGHT", "GEOMETRIC", "SYSTEM",
                "#ffffff", "#f1f5f9", "#dbe3ec", "#0f172a", "#0f2a44",
                "#1d4ed8", "#0e7490", "#7c3aed", "#0369a1", "#15803d", "#b45309", "#b91c1c"),
    "FOREST": _t("Forest Green (light)", "LIGHT", "OLDSTYLE", "HUMANIST",
                 "#fbfdf9", "#f1f6ee", "#d9e5d2", "#14281a", "#14281a",
                 "#166534", "#a16207", "#0f766e", "#0369a1", "#15803d", "#a16207", "#b91c1c"),
    "SUNSET": _t("Sunset Orange (light)", "LIGHT", "SERIF", "SYSTEM",
                 "#fffdfb", "#fbf3ec", "#ecd9c8", "#2a1a10", "#3b1f12",
                 "#c2410c", "#9f1239", "#6d28d9", "#0369a1", "#15803d", "#a16207", "#b91c1c"),
    "ROYAL": _t("Royal Purple (light)", "LIGHT", "SERIF", "HUMANIST",
                "#fdfcff", "#f4f1fa", "#ddd6ee", "#1e1033", "#2a1650",
                "#6d28d9", "#be185d", "#0369a1", "#0369a1", "#15803d", "#a16207", "#b91c1c"),
    "SLATE": _t("Slate Monochrome (light)", "LIGHT", "SYSTEM", "SYSTEM",
                "#ffffff", "#f3f4f6", "#d1d5db", "#111827", "#1f2937",
                "#334155", "#475569", "#0f766e", "#0369a1", "#15803d", "#a16207", "#b91c1c"),
    "CONTRAST": _t("High contrast (light)", "LIGHT", "SYSTEM", "SYSTEM",
                   "#ffffff", "#f5f5f5", "#6b7280", "#000000", "#000000",
                   "#0000cc", "#7a1f00", "#005a00", "#00468c", "#005a00", "#6b4400", "#a00000"),
    "MIDNIGHT": _t("Midnight Blue (dark)", "DARK", "GEOMETRIC", "SYSTEM",
                   "#0f172a", "#0b1220", "#1e293b", "#e2e8f0", "#020617",
                   "#60a5fa", "#34d399", "#f472b6", "#38bdf8", "#4ade80", "#fbbf24", "#f87171"),
    "CHARCOAL": _t("Charcoal Amber (dark)", "DARK", "SYSTEM", "SYSTEM",
                   "#1c1917", "#141210", "#292524", "#f5f5f4", "#0c0a09",
                   "#f59e0b", "#fb7185", "#22d3ee", "#38bdf8", "#4ade80", "#fbbf24", "#f87171"),
}  # fmt: skip
DEFAULT = PRESETS["IRBS_LIGHT"]["colors"]
THEME_CHOICES = [(k, v["label"]) for k, v in PRESETS.items()] + [("CUSTOM", "Custom (my own mix)")]
