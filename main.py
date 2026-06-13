"""Buscador de duplicados con interfaz tipo Tinder (Kivy / Android).

Gestos:
    - Swipe IZQUIERDA  -> Conservar (no borrar)
    - Swipe DERECHA    -> Borrar (mover a la papelera de la app)

También hay botones por si preferís no usar gestos.

Los archivos "borrados" se mueven a una papelera dentro de Descargas
(.MarcottiDuplicados_Papelera) para que el borrado sea reversible. Desde la
pantalla final podés vaciarla definitivamente.
"""

from __future__ import annotations

import os
import threading

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Line, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import AsyncImage, Image
from kivy.uix.label import Label
from kivy.uix.widget import Widget

import dedup

# Paleta
BG = (0.08, 0.09, 0.12, 1)
CARD_BG = (0.16, 0.17, 0.22, 1)
GREEN = (0.20, 0.78, 0.45, 1)
RED = (0.93, 0.30, 0.36, 1)
TEXT = (0.93, 0.94, 0.97, 1)
MUTED = (0.62, 0.65, 0.72, 1)

TRASH_DIRNAME = ".MarcottiDuplicados_Papelera"


# --------------------------------------------------------------------------- #
# Integración con Android (permisos y rutas). Degrada en PC.
# --------------------------------------------------------------------------- #
def storage_base() -> str:
    try:
        from android.storage import primary_external_storage_path

        return primary_external_storage_path()
    except Exception:
        return os.path.expanduser("~")


def target_directories() -> list:
    base = storage_base()
    candidates = [
        os.path.join(base, "Download"),
        os.path.join(base, "Downloads"),
        os.path.join(base, "Documents"),
        os.path.join(base, "Documentos"),
    ]
    dirs = [d for d in candidates if os.path.isdir(d)]
    # Si no existe ninguna (p. ej. en PC), usar el home para no quedar en blanco.
    return dirs or [base]


def request_storage_permissions() -> None:
    """Pide permisos de almacenamiento en Android (no-op en PC)."""
    # Permisos clásicos (Android <= 10).
    try:
        from android.permissions import request_permissions, Permission

        request_permissions(
            [Permission.READ_EXTERNAL_STORAGE, Permission.WRITE_EXTERNAL_STORAGE]
        )
    except Exception:
        pass

    # "Acceso a todos los archivos" (Android 11+, API 30+).
    try:
        from jnius import autoclass

        Build = autoclass("android.os.Build$VERSION")
        if Build.SDK_INT >= 30:
            Environment = autoclass("android.os.Environment")
            if not Environment.isExternalStorageManager():
                Intent = autoclass("android.content.Intent")
                Settings = autoclass("android.provider.Settings")
                Uri = autoclass("android.net.Uri")
                PythonActivity = autoclass("org.kivy.android.PythonActivity")
                activity = PythonActivity.mActivity
                intent = Intent(
                    Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION
                )
                intent.setData(
                    Uri.parse("package:" + activity.getPackageName())
                )
                activity.startActivity(intent)
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# Tarjeta con preview del archivo
# --------------------------------------------------------------------------- #
def make_preview(info: dedup.FileInfo) -> Widget:
    """Devuelve un widget de preview adecuado al tipo de archivo."""
    if info.is_image:
        return Image(source=info.path, allow_stretch=True, keep_ratio=True)
    if info.is_pdf:
        png = _render_pdf_first_page(info.path)
        if png:
            return Image(source=png, allow_stretch=True, keep_ratio=True)
    # Sin preview: ícono textual con la extensión.
    lbl = Label(
        text=(info.ext.upper().lstrip(".") or "ARCHIVO"),
        font_size="48sp",
        color=MUTED,
        bold=True,
    )
    return lbl


_PDF_CACHE: dict = {}


def _render_pdf_first_page(path: str):
    """Renderiza la primera página del PDF a un PNG temporal (o None)."""
    if path in _PDF_CACHE:
        return _PDF_CACHE[path]
    try:
        import fitz  # PyMuPDF

        from kivy.app import App as _App

        cache_dir = _App.get_running_app().user_data_dir
        out = os.path.join(cache_dir, "pdfprev_" + str(abs(hash(path))) + ".png")
        with fitz.open(path) as doc:
            page = doc.load_page(0)
            pix = page.get_pixmap(matrix=fitz.Matrix(1.2, 1.2))
            pix.save(out)
        _PDF_CACHE[path] = out
        return out
    except Exception:
        _PDF_CACHE[path] = None
        return None


class SwipeCard(FloatLayout):
    """Tarjeta arrastrable estilo Tinder."""

    def __init__(self, info: dedup.FileInfo, group: dedup.DuplicateGroup,
                 on_decision, **kwargs):
        super().__init__(**kwargs)
        self.info = info
        self.group = group
        self.on_decision = on_decision
        self._touch_origin = None
        self.size_hint = (0.86, 0.70)
        self.pos_hint = {"center_x": 0.5, "center_y": 0.60}

        # Fondo redondeado.
        with self.canvas.before:
            self._bg_color = Color(*CARD_BG)
            self._bg = RoundedRectangle(radius=[dp(22)])
            self._border_color = Color(0, 0, 0, 0)
            self._border = Line(width=dp(3))
        self.bind(pos=self._sync_bg, size=self._sync_bg)

        # Contenido (ocupa toda la tarjeta).
        root = BoxLayout(
            orientation="vertical",
            padding=dp(14),
            spacing=dp(8),
            size_hint=(1, 1),
            pos_hint={"x": 0, "y": 0},
        )

        preview = make_preview(info)
        preview_box = BoxLayout(size_hint_y=0.6)
        preview_box.add_widget(preview)
        root.add_widget(preview_box)

        root.add_widget(
            Label(
                text=info.name,
                color=TEXT,
                font_size="18sp",
                bold=True,
                shorten=True,
                shorten_from="center",
                size_hint_y=None,
                height=dp(28),
            )
        )
        meta = (
            f"[color=9aa0ad]Carpeta:[/color] {os.path.basename(info.folder)}\n"
            f"[color=9aa0ad]Peso:[/color] {dedup.human_size(info.size)}    "
            f"[color=9aa0ad]Motivo:[/color] {group.reason}"
        )
        root.add_widget(
            Label(
                text=meta,
                markup=True,
                color=MUTED,
                font_size="13sp",
                halign="center",
                valign="top",
                size_hint_y=None,
                height=dp(48),
            )
        )
        keep = group.original
        root.add_widget(
            Label(
                text=f"[color=20c772]Se conserva:[/color] {keep.name}",
                markup=True,
                color=MUTED,
                font_size="12sp",
                shorten=True,
                shorten_from="center",
                size_hint_y=None,
                height=dp(22),
            )
        )
        self.add_widget(root)

        # Sellos KEEP / DELETE que aparecen al arrastrar.
        self._stamp = Label(
            text="",
            markup=True,
            font_size="34sp",
            bold=True,
            opacity=0,
            pos_hint={"center_x": 0.5, "top": 0.98},
            size_hint=(1, None),
            height=dp(50),
        )
        self.add_widget(self._stamp)

    def _sync_bg(self, *_):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._border.rounded_rectangle = (
            self.x, self.y, self.width, self.height, dp(22),
        )

    # --- Gestos -------------------------------------------------------------
    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self._touch_origin = (touch.x, touch.y, self.center_x, self.center_y)
            return True
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if not self._touch_origin:
            return super().on_touch_move(touch)
        ox, oy, cx, cy = self._touch_origin
        dx = touch.x - ox
        self.center_x = cx + dx
        self.center_y = cy + (touch.y - oy) * 0.25
        self.rotation = max(-18, min(18, dx / 16.0))
        self._update_hint(dx)
        return True

    def on_touch_up(self, touch):
        if not self._touch_origin:
            return super().on_touch_up(touch)
        ox, _oy, cx, _cy = self._touch_origin
        dx = touch.x - ox
        self._touch_origin = None
        threshold = self.width * 0.32
        if dx > threshold:
            self._fly_out(delete=True)
        elif dx < -threshold:
            self._fly_out(delete=False)
        else:
            self._reset()
        return True

    # rotation property (Kivy no la trae en FloatLayout: usamos canvas Rotate).
    _rotation = 0.0

    @property
    def rotation(self):
        return self._rotation

    @rotation.setter
    def rotation(self, value):
        self._rotation = value  # visual de rotación se omite para simplicidad

    def _update_hint(self, dx):
        if dx > dp(20):
            self._stamp.text = "[color=ee4c5c]BORRAR  >>[/color]"
            self._stamp.opacity = min(1.0, dx / (self.width * 0.32))
            self._border_color.rgba = RED
        elif dx < dp(-20):
            self._stamp.text = "[color=33c772]<<  CONSERVAR[/color]"
            self._stamp.opacity = min(1.0, -dx / (self.width * 0.32))
            self._border_color.rgba = GREEN
        else:
            self._stamp.opacity = 0
            self._border_color.rgba = (0, 0, 0, 0)

    def _reset(self):
        self._border_color.rgba = (0, 0, 0, 0)
        Animation(
            center_x=self.parent.center_x,
            center_y=self.parent.center_y + dp(20),
            opacity=1,
            d=0.18,
            t="out_quad",
        ).start(self)
        self._stamp.opacity = 0

    def _fly_out(self, delete: bool):
        target_x = self.parent.width * (1.6 if delete else -0.6)
        anim = Animation(center_x=target_x, opacity=0, d=0.28, t="in_quad")
        anim.bind(on_complete=lambda *_: self.on_decision(self, delete))
        anim.start(self)

    # Botones programáticos.
    def decide(self, delete: bool):
        self._fly_out(delete=delete)


# --------------------------------------------------------------------------- #
# UI principal
# --------------------------------------------------------------------------- #
class DuplicadosApp(App):
    def build(self):
        Window.clearcolor = BG
        self.groups = []
        self.queue = []  # lista de (FileInfo, DuplicateGroup)
        self.index = 0
        self.deleted = 0
        self.kept = 0
        self.freed = 0
        self.trash_dir = os.path.join(
            target_directories()[0] if target_directories() else storage_base(),
            TRASH_DIRNAME,
        )

        self.root_layout = FloatLayout()
        self._show_status("Pedí permiso de acceso a archivos y tocá «Escanear».")
        self._add_scan_button()
        Clock.schedule_once(lambda *_: request_storage_permissions(), 0.5)
        return self.root_layout

    # --- helpers de pantalla ----------------------------------------------
    def _clear(self):
        self.root_layout.clear_widgets()

    def _show_status(self, msg, sub=""):
        box = BoxLayout(
            orientation="vertical",
            spacing=dp(10),
            padding=dp(24),
            size_hint=(0.9, None),
            height=dp(160),
            pos_hint={"center_x": 0.5, "center_y": 0.5},
        )
        box.add_widget(
            Label(text=msg, color=TEXT, font_size="18sp", halign="center")
        )
        if sub:
            box.add_widget(
                Label(text=sub, color=MUTED, font_size="13sp", halign="center")
            )
        self._status_box = box
        self.root_layout.add_widget(box)

    def _add_scan_button(self):
        btn = Button(
            text="Escanear duplicados",
            size_hint=(0.7, None),
            height=dp(56),
            pos_hint={"center_x": 0.5, "y": 0.12},
            background_color=GREEN,
            font_size="17sp",
            bold=True,
        )
        btn.bind(on_release=lambda *_: self.start_scan())
        self.root_layout.add_widget(btn)

    # --- escaneo -----------------------------------------------------------
    def start_scan(self):
        self._clear()
        self._show_status("Escaneando…", "Esto puede tardar con muchos archivos.")
        threading.Thread(target=self._scan_thread, daemon=True).start()

    def _scan_thread(self):
        dirs = target_directories()

        def progress(msg):
            Clock.schedule_once(lambda *_: self._set_sub(msg), 0)

        groups = dedup.find_duplicates(
            dirs, exclude_names=[TRASH_DIRNAME], on_progress=progress
        )
        Clock.schedule_once(lambda *_: self._scan_done(groups), 0)

    def _set_sub(self, msg):
        if getattr(self, "_status_box", None) and len(self._status_box.children) > 0:
            self._status_box.children[0].text = msg

    def _scan_done(self, groups):
        self.groups = groups
        self.queue = [(d, g) for g in groups for d in g.duplicates]
        self.index = 0
        self._clear()
        if not self.queue:
            self._show_status(
                "¡No hay duplicados!",
                "Tus carpetas de Descargas y Documentos están limpias.",
            )
            return
        self._build_swipe_screen()
        self._next_card()

    # --- pantalla de swipe -------------------------------------------------
    def _build_swipe_screen(self):
        # Cabecera con contador.
        self.header = Label(
            text="",
            color=MUTED,
            font_size="14sp",
            size_hint=(1, None),
            height=dp(34),
            pos_hint={"center_x": 0.5, "top": 1},
        )
        self.root_layout.add_widget(self.header)

        # Botones inferiores.
        bar = BoxLayout(
            size_hint=(0.9, None),
            height=dp(64),
            spacing=dp(20),
            pos_hint={"center_x": 0.5, "y": 0.03},
        )
        keep_btn = Button(
            text="<  Conservar",
            background_color=GREEN,
            font_size="16sp",
            bold=True,
        )
        del_btn = Button(
            text="Borrar  >",
            background_color=RED,
            font_size="16sp",
            bold=True,
        )
        keep_btn.bind(on_release=lambda *_: self._button_decide(False))
        del_btn.bind(on_release=lambda *_: self._button_decide(True))
        bar.add_widget(keep_btn)
        bar.add_widget(del_btn)
        self.root_layout.add_widget(bar)
        self.card = None

    def _button_decide(self, delete):
        if self.card:
            self.card.decide(delete)

    def _next_card(self):
        if self.index >= len(self.queue):
            self._show_summary()
            return
        info, group = self.queue[self.index]
        self.header.text = (
            f"{self.index + 1} / {len(self.queue)}   ·   "
            f"borrados: {self.deleted}   conservados: {self.kept}"
        )
        self.card = SwipeCard(info, group, on_decision=self._on_decision)
        self.root_layout.add_widget(self.card)

    def _on_decision(self, card, delete):
        self.root_layout.remove_widget(card)
        info = card.info
        if delete:
            try:
                dedup.move_to_trash(info.path, self.trash_dir)
                self.deleted += 1
                self.freed += info.size
            except OSError:
                pass
        else:
            self.kept += 1
        self.index += 1
        self._next_card()

    # --- resumen final -----------------------------------------------------
    def _show_summary(self):
        self._clear()
        msg = (
            f"Listo\n\n"
            f"Borrados: {self.deleted}\n"
            f"Conservados: {self.kept}\n"
            f"Espacio liberado: {dedup.human_size(self.freed)}"
        )
        self._show_status(msg)
        info = Label(
            text=(
                "Los archivos borrados están en la papelera:\n"
                f"{self.trash_dir}\n"
                "Podés recuperarlos hasta que la vacíes."
            ),
            color=MUTED,
            font_size="12sp",
            halign="center",
            size_hint=(0.9, None),
            height=dp(80),
            pos_hint={"center_x": 0.5, "center_y": 0.30},
        )
        self.root_layout.add_widget(info)

        empty_btn = Button(
            text="Vaciar papelera (definitivo)",
            size_hint=(0.7, None),
            height=dp(52),
            pos_hint={"center_x": 0.5, "y": 0.12},
            background_color=RED,
            font_size="15sp",
        )
        empty_btn.bind(on_release=lambda *_: self._empty_trash(empty_btn))
        self.root_layout.add_widget(empty_btn)

    def _empty_trash(self, btn):
        import shutil

        try:
            if os.path.isdir(self.trash_dir):
                shutil.rmtree(self.trash_dir)
            btn.text = "Papelera vacía"
            btn.disabled = True
        except OSError:
            btn.text = "No se pudo vaciar"


if __name__ == "__main__":
    DuplicadosApp().run()
