"""Configuración persistente y temas de la app.

Guarda las preferencias del usuario en un JSON dentro del directorio de datos
de la app. No depende de Kivy para poder probarse aparte.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict

# --------------------------------------------------------------------------- #
# Temas (colores en formato (r, g, b, a) con valores 0..1)
# --------------------------------------------------------------------------- #
THEMES: Dict[str, Dict[str, tuple]] = {
    "dark": {
        "bg": (0.08, 0.09, 0.12, 1),
        "card": (0.16, 0.17, 0.22, 1),
        "surface": (0.20, 0.22, 0.28, 1),
        "text": (0.93, 0.94, 0.97, 1),
        "muted": (0.62, 0.65, 0.72, 1),
        "primary": (0.20, 0.78, 0.45, 1),
        "danger": (0.93, 0.30, 0.36, 1),
        "accent": (0.30, 0.55, 0.95, 1),
    },
    "light": {
        "bg": (0.94, 0.95, 0.97, 1),
        "card": (1, 1, 1, 1),
        "surface": (0.90, 0.92, 0.95, 1),
        "text": (0.10, 0.12, 0.16, 1),
        "muted": (0.42, 0.46, 0.53, 1),
        "primary": (0.13, 0.69, 0.40, 1),
        "danger": (0.86, 0.24, 0.30, 1),
        "accent": (0.16, 0.45, 0.90, 1),
    },
}

DEFAULTS: Dict[str, Any] = {
    "theme": "dark",
    "categories": ["Todos"],   # filtro por tipo activo
    "smart_confirm": True,      # pedir confirmación antes del borrado inteligente
    "preview": True,            # mostrar previsualización en las tarjetas
    "preview_quality": "media", # baja / media / alta (resolución del preview)
}


class AppConfig:
    def __init__(self, path: str):
        self.path = path
        self.data: Dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                stored = json.load(fh)
            for k, v in stored.items():
                self.data[k] = v
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value
        self.save()

    # --- helpers de tema ---------------------------------------------------
    def palette(self) -> Dict[str, tuple]:
        return THEMES.get(self.get("theme", "dark"), THEMES["dark"])

    def toggle_theme(self) -> str:
        new = "light" if self.get("theme") == "dark" else "dark"
        self.set("theme", new)
        return new

    def preview_scale(self) -> float:
        """Factor de resolución del render de PDF según la calidad elegida."""
        return {"baja": 0.6, "media": 1.0, "alta": 1.5}.get(
            self.get("preview_quality", "media"), 1.0
        )


def hex_color(rgba: tuple) -> str:
    """Convierte (r,g,b,a) 0..1 a 'rrggbb' para usar en markup de Kivy."""
    r, g, b = (int(max(0, min(1, c)) * 255) for c in rgba[:3])
    return f"{r:02x}{g:02x}{b:02x}"
