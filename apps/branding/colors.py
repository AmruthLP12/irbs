"""WCAG contrast helpers, so a brand colour can never make buttons or links unreadable."""


def _lin(v):
    v /= 255
    return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4


def luminance(hex_color):
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def readable_on(color, light="#ffffff", dark="#0b1215"):
    """Text colour (white or near-black) with the better contrast on `color`."""
    return light if contrast(color, light) >= contrast(color, dark) else dark
