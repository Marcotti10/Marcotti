"""Configuración persistente y temas para Marcotti Fotos."""

from __future__ import annotations

import json
import os
from typing import Any, Dict

THEMES: Dict[str, Dict[str, tuple]] = {
    "dark": {
        "grad_top": (0.07, 0.08, 0.12, 1),
        "grad_bottom": (0.12, 0.09, 0.17, 1),
        "card": (0.15, 0.16, 0.21, 1),
        "shadow": (0, 0, 0, 0.45),
        "text": (0.96, 0.97, 0.99, 1),
        "muted": (0.66, 0.69, 0.77, 1),
        "primary": (0.16, 0.80, 0.50, 1),   # conservar (verde)
        "danger": (0.97, 0.30, 0.40, 1),    # borrar (rojo)
        "accent": (0.45, 0.55, 1.0, 1),
        "track": (0.25, 0.27, 0.33, 1),
    },
    "light": {
        "grad_top": (0.97, 0.98, 1.0, 1),
        "grad_bottom": (0.90, 0.93, 0.99, 1),
        "card": (1, 1, 1, 1),
        "shadow": (0.20, 0.22, 0.30, 0.25),
        "text": (0.10, 0.12, 0.17, 1),
        "muted": (0.40, 0.44, 0.52, 1),
        "primary": (0.10, 0.70, 0.44, 1),
        "danger": (0.90, 0.24, 0.34, 1),
        "accent": (0.20, 0.45, 0.95, 1),
        "track": (0.82, 0.85, 0.90, 1),
    },
}

DEFAULTS: Dict[str, Any] = {
    "theme": "dark",
    "sort": "recientes",   # recientes | antiguos | grandes
    "kinds": "todos",      # todos | fotos | videos
}


class Cfg:
    def __init__(self, path: str):
        self.path = path
        self.data = dict(DEFAULTS)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                self.data.update(json.load(fh))
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def get(self, k: str, d: Any = None) -> Any:
        return self.data.get(k, DEFAULTS.get(k, d))

    def set(self, k: str, v: Any) -> None:
        self.data[k] = v
        self.save()

    def palette(self) -> Dict[str, tuple]:
        return THEMES.get(self.get("theme", "dark"), THEMES["dark"])

    def toggle_theme(self) -> str:
        new = "light" if self.get("theme") == "dark" else "dark"
        self.set("theme", new)
        return new


def hex_color(rgba: tuple) -> str:
    r, g, b = (int(max(0, min(1, c)) * 255) for c in rgba[:3])
    return f"{r:02x}{g:02x}{b:02x}"
