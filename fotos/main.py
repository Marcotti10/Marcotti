"""Marcotti Fotos - limpiá tu galería estilo Tinder.

Te muestra TODAS tus fotos y videos, de a uno, con previsualización:
    - Swipe a la DERECHA  -> CONSERVAR
    - Swipe a la IZQUIERDA -> BORRAR (va a la papelera, reversible)

También hay botones (✕ borrar / ✓ conservar) y un botón Deshacer.
"""

from __future__ import annotations

import os
import threading

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import (
    Color,
    Ellipse,
    Line,
    Mesh,
    PopMatrix,
    PushMatrix,
    Rectangle,
    Rotate,
    RoundedRectangle,
    Scale,
    StencilPop,
    StencilPush,
    StencilUnUse,
    StencilUse,
)
from kivy.graphics.texture import Texture
from kivy.metrics import dp
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import Screen, ScreenManager, SlideTransition
from kivy.uix.widget import Widget

import media
import theme

TRASH_DIRNAME = ".MarcottiFotos_Papelera"


# --------------------------------------------------------------------------- #
# Android (rutas / permisos)
# --------------------------------------------------------------------------- #
def storage_base() -> str:
    try:
        from android.storage import primary_external_storage_path
        return primary_external_storage_path()
    except Exception:
        return os.path.expanduser("~")


def scan_dirs() -> list:
    """Carpetas a escanear: todo el almacenamiento (se saltea Android/ y ocultas)."""
    base = storage_base()
    return [base] if os.path.isdir(base) else [os.path.expanduser("~")]


def request_permissions_android() -> None:
    try:
        from android.permissions import request_permissions, Permission
        request_permissions([Permission.READ_EXTERNAL_STORAGE,
                             Permission.WRITE_EXTERNAL_STORAGE,
                             Permission.READ_MEDIA_IMAGES,
                             Permission.READ_MEDIA_VIDEO])
    except Exception:
        pass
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
                act = PythonActivity.mActivity
                intent = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION)
                intent.setData(Uri.parse("package:" + act.getPackageName()))
                act.startActivity(intent)
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# Helpers de color / gráficos
# --------------------------------------------------------------------------- #
def C(name: str) -> tuple:
    return App.get_running_app().cfg.palette()[name]


def H(name: str) -> str:
    return theme.hex_color(C(name))


def vgradient_texture(c_top, c_bottom, n=128) -> Texture:
    tex = Texture.create(size=(1, n), colorfmt="rgba")
    buf = bytearray()
    for i in range(n):
        t = i / (n - 1)
        for k in range(4):
            buf.append(int((c_bottom[k] * (1 - t) + c_top[k] * t) * 255))
    tex.blit_buffer(bytes(buf), colorfmt="rgba", bufferfmt="ubyte")
    tex.wrap = "clamp_to_edge"
    return tex


def add_background(widget):
    """(obsoleto) Ver GradientRoot."""
    pass


class GradientRoot(FloatLayout):
    """FloatLayout que dibuja el degradado del tema como fondo propio."""

    def __init__(self, **kw):
        super().__init__(**kw)
        tex = vgradient_texture(C("grad_top"), C("grad_bottom"))
        with self.canvas.before:
            Color(1, 1, 1, 1)
            self._r = Rectangle(texture=tex)
        self.bind(pos=self._u, size=self._u)

    def _u(self, *_):
        self._r.pos = self.pos
        self._r.size = self.size


# --------------------------------------------------------------------------- #
# Botón circular con ícono vectorial (✓ / ✕ / deshacer)
# --------------------------------------------------------------------------- #
class CircleButton(ButtonBehavior, Widget):
    def __init__(self, kind, fill, on_tap, diameter=dp(72), **kw):
        super().__init__(**kw)
        self.kind = kind
        self.fill = fill
        self.size_hint = (None, None)
        self.size = (diameter, diameter)
        self._on_tap = on_tap
        with self.canvas:
            self._c1 = Color(*fill)
            self._circle = Ellipse()
            self._c2 = Color(1, 1, 1, 1)
            self._icon = Line(width=dp(3.2), cap="round", joint="round")
        self.bind(pos=self._draw, size=self._draw)
        self.bind(on_release=lambda *_: self._on_tap())

    def _draw(self, *_):
        self._circle.pos = self.pos
        self._circle.size = self.size
        x, y = self.pos
        w, h = self.size
        cx, cy = x + w / 2, y + h / 2
        r = w * 0.22
        if self.kind == "check":
            self._icon.points = [cx - r, cy - r * 0.1,
                                 cx - r * 0.2, cy - r * 0.8,
                                 cx + r, cy + r * 0.7]
        elif self.kind == "cross":
            self._icon.points = [cx - r, cy - r, cx + r, cy + r]
            # segunda diagonal con una segunda línea
        elif self.kind == "undo":
            # flecha curva simple
            self._icon.points = [cx + r, cy + r * 0.9, cx - r, cy,
                                 cx + r * 0.2, cy - r * 0.9]

    def set_colors(self):
        self._c1.rgba = self.fill


class CrossButton(CircleButton):
    """Cruz (dos diagonales)."""

    def __init__(self, **kw):
        super().__init__(kind="cross", **kw)
        with self.canvas:
            self._c3 = Color(1, 1, 1, 1)
            self._icon2 = Line(width=dp(3.2), cap="round")
        self.bind(pos=self._draw2, size=self._draw2)

    def _draw2(self, *_):
        x, y = self.pos
        w, h = self.size
        cx, cy = x + w / 2, y + h / 2
        r = w * 0.22
        self._icon2.points = [cx - r, cy + r, cx + r, cy - r]


# --------------------------------------------------------------------------- #
# Tarjeta de foto/video
# --------------------------------------------------------------------------- #
class PhotoCard(FloatLayout):
    def __init__(self, item, on_decision, **kwargs):
        super().__init__(**kwargs)
        self.item = item
        self.on_decision = on_decision
        self._touch_origin = None
        self.size_hint = (0.9, 0.74)
        self.pos_hint = {"center_x": 0.5, "center_y": 0.57}

        with self.canvas.before:
            PushMatrix()
            self._rot = Rotate(angle=0, origin=self.center)
            self._scale = Scale(0.92, 0.92, 1, origin=self.center)
            # sombra
            self._shadow_c = Color(*C("shadow"))
            self._shadow = RoundedRectangle(radius=[dp(26)])
            # recorte redondeado de la tarjeta
            StencilPush()
            self._mask = RoundedRectangle(radius=[dp(24)])
            StencilUse()
            self._card_c = Color(*C("card"))
            self._card = RoundedRectangle(radius=[dp(24)])
        with self.canvas.after:
            StencilUnUse()
            self._mask2 = RoundedRectangle(radius=[dp(24)])
            StencilPop()
            PopMatrix()
        self.bind(pos=self._sync, size=self._sync)

        # Imagen (se carga en hilo).
        self._img = Image(fit_mode="cover", size_hint=(1, 1),
                          pos_hint={"x": 0, "y": 0})
        self.add_widget(self._img)
        self._loading = Label(text="Cargando…", color=C("muted"),
                              pos_hint={"center_x": 0.5, "center_y": 0.5},
                              size_hint=(None, None))
        self.add_widget(self._loading)
        threading.Thread(target=self._load_thumb, daemon=True).start()

        # Degradado inferior para legibilidad del texto.
        grad = vgradient_texture((0, 0, 0, 0), (0, 0, 0, 0.78))
        self._overlay = Image(texture=grad, fit_mode="fill",
                              size_hint=(1, 0.34),
                              pos_hint={"x": 0, "y": 0})
        self.add_widget(self._overlay)

        # Info abajo.
        kind_txt = "VIDEO" if item.is_video else "FOTO"
        self._info = Label(
            text=f"[b]{item.name}[/b]\n[size=12sp]{kind_txt} · "
                 f"{media.human_size(item.size)} · {os.path.basename(item.folder)}[/size]",
            markup=True, color=(1, 1, 1, 1), font_size="16sp",
            halign="left", valign="bottom", shorten=True,
            shorten_from="right", size_hint=(0.92, 0.2),
            pos_hint={"x": 0.05, "y": 0.04})
        self._info.bind(size=lambda *a: setattr(self._info, "text_size",
                                                self._info.size))
        self.add_widget(self._info)

        # Badge de play para videos.
        if item.is_video:
            self.add_widget(VideoBadge(pos_hint={"center_x": 0.5, "center_y": 0.55}))

        # Sellos de decisión.
        self._stamp = Label(text="", markup=True, font_size="40sp", bold=True,
                            opacity=0, pos_hint={"center_x": 0.5, "top": 0.96},
                            size_hint=(1, None), height=dp(56))
        self.add_widget(self._stamp)

        self.opacity = 0
        Clock.schedule_once(self._animate_in, 0)

    def _animate_in(self, *_):
        Animation(opacity=1, d=0.16).start(self)
        Animation(x=1.0, y=1.0, d=0.24, t="out_back").start(self._scale)

    def _load_thumb(self):
        app = App.get_running_app()
        out = media.cache_path(self.item.path, app.user_data_dir, 720)
        ok = media.make_thumbnail(self.item, out, target=720)
        src = out if ok else (self.item.path if not self.item.is_video else None)
        Clock.schedule_once(lambda *_: self._set_img(src), 0)

    def _set_img(self, src):
        if src and os.path.exists(src):
            self._img.source = src
            self._img.reload()
            if self._loading.parent:
                self.remove_widget(self._loading)
        else:
            self._loading.text = "Sin vista previa"

    def _sync(self, *_):
        for r in (self._card, self._mask, self._mask2):
            r.pos = self.pos
            r.size = self.size
        self._shadow.pos = (self.x - dp(3), self.y - dp(6))
        self._shadow.size = (self.width + dp(6), self.height + dp(6))
        self._rot.origin = self.center
        self._scale.origin = self.center

    # --- gestos -----------------------------------------------------------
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
        self.center_y = cy + (touch.y - oy) * 0.22
        self._rot.angle = max(-15, min(15, -dx / 20.0))
        self._hint(dx)
        return True

    def on_touch_up(self, touch):
        if not self._touch_origin:
            return super().on_touch_up(touch)
        ox, _oy, _cx, _cy = self._touch_origin
        dx = touch.x - ox
        self._touch_origin = None
        thr = self.width * 0.28
        if dx > thr:
            self._fly(keep=True)
        elif dx < -thr:
            self._fly(keep=False)
        else:
            self._reset()
        return True

    def _hint(self, dx):
        thr = self.width * 0.28
        if dx > dp(12):
            self._stamp.text = f"[color={H('primary')}]CONSERVAR[/color]"
            self._stamp.opacity = min(1.0, dx / thr)
        elif dx < dp(-12):
            self._stamp.text = f"[color={H('danger')}]BORRAR[/color]"
            self._stamp.opacity = min(1.0, -dx / thr)
        else:
            self._stamp.opacity = 0

    def _reset(self):
        self._stamp.opacity = 0
        Animation(center_x=self.parent.center_x,
                  center_y=self.parent.center_y + dp(20), d=0.18,
                  t="out_quad").start(self)
        Animation(angle=0, d=0.18).start(self._rot)

    def _fly(self, keep: bool):
        tx = self.parent.width * (1.7 if keep else -0.7)
        anim = Animation(center_x=tx, opacity=0, d=0.28, t="in_quad")
        anim.bind(on_complete=lambda *_: self.on_decision(self, keep))
        anim.start(self)
        Animation(angle=(-26 if keep else 26), d=0.28).start(self._rot)

    def decide(self, keep: bool):
        self._fly(keep=keep)


class VideoBadge(Widget):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.size_hint = (None, None)
        self.size = (dp(72), dp(72))
        with self.canvas:
            Color(0, 0, 0, 0.45)
            self._circle = Ellipse()
            Color(1, 1, 1, 0.95)
            self._tri = Mesh(mode="triangle_fan")
        self.bind(pos=self._draw, size=self._draw)

    def _draw(self, *_):
        self._circle.pos = self.pos
        self._circle.size = self.size
        x, y = self.pos
        w, h = self.size
        cx, cy = x + w / 2, y + h / 2
        r = w * 0.22
        verts = [cx - r * 0.7, cy - r, 0, 0,
                 cx - r * 0.7, cy + r, 0, 0,
                 cx + r, cy, 0, 0]
        self._tri.vertices = verts
        self._tri.indices = [0, 1, 2]


# --------------------------------------------------------------------------- #
# Pantalla: Inicio
# --------------------------------------------------------------------------- #
def pill_button(text, color, on_tap, **kw):
    # Texto oscuro si el fondo es claro, blanco si es oscuro (para contraste).
    lum = 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2]
    txt = (0.10, 0.12, 0.17, 1) if lum > 0.62 else (1, 1, 1, 1)
    b = Button(text=text, background_normal="", background_color=color,
               color=txt, bold=True,
               font_size=kw.pop("font_size", "15sp"), **kw)
    b.bind(on_release=lambda *_: on_tap())
    return b


class HomeScreen(Screen):
    def on_pre_enter(self, *_):
        self.build()

    def build(self):
        app = App.get_running_app()
        Window.clearcolor = C("grad_top")
        self.clear_widgets()
        bg = GradientRoot()
        root = BoxLayout(orientation="vertical", padding=dp(22), spacing=dp(14),
                         size_hint=(1, 1), pos_hint={"x": 0, "y": 0})

        top = BoxLayout(size_hint_y=None, height=dp(50))
        top.add_widget(Label(text="Marcotti Fotos", color=C("text"),
                             font_size="26sp", bold=True, halign="left",
                             valign="middle"))
        tname = "Oscuro" if app.cfg.get("theme") == "dark" else "Claro"
        top.add_widget(pill_button(tname, C("accent"), self._toggle_theme,
                                   size_hint_x=None, width=dp(96),
                                   font_size="13sp"))
        root.add_widget(top)

        root.add_widget(Label(
            text="Revisá tus fotos y videos de a uno y decidí.\n"
                 "[b]Derecha = conservar[/b]   ·   [b]Izquierda = borrar[/b]",
            markup=True, color=C("muted"), font_size="14sp", halign="center",
            size_hint_y=None, height=dp(54)))

        root.add_widget(self._segment("Mostrar:", "kinds",
                                      [("Todos", "todos"), ("Fotos", "fotos"),
                                       ("Videos", "videos")]))
        root.add_widget(self._segment("Orden:", "sort",
                                      [("Recientes", "recientes"),
                                       ("Antiguos", "antiguos"),
                                       ("Grandes", "grandes")]))

        root.add_widget(Widget())

        root.add_widget(pill_button("Empezar a revisar", C("primary"),
                                    app.start_review, size_hint_y=None,
                                    height=dp(60), font_size="18sp"))
        n = len(media.list_trash(app.trash_dir))
        root.add_widget(pill_button(f"Papelera ({n})", C("card"),
                                    lambda: setattr(app.sm, "current", "trash"),
                                    size_hint_y=None, height=dp(48),
                                    font_size="14sp"))
        bg.add_widget(root)
        self.add_widget(bg)

    def _segment(self, label, key, options):
        app = App.get_running_app()
        box = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(74),
                        spacing=dp(6))
        box.add_widget(Label(text=label, color=C("muted"), font_size="13sp",
                             halign="left", size_hint_y=None, height=dp(20)))
        row = BoxLayout(spacing=dp(8))
        current = app.cfg.get(key)
        for text, val in options:
            sel = (val == current)
            b = pill_button(text, C("primary") if sel else C("card"),
                            lambda v=val: self._pick(key, v), font_size="14sp")
            row.add_widget(b)
        box.add_widget(row)
        return box

    def _pick(self, key, val):
        App.get_running_app().cfg.set(key, val)
        self.build()

    def _toggle_theme(self):
        App.get_running_app().cfg.toggle_theme()
        self.build()


# --------------------------------------------------------------------------- #
# Pantalla: Swipe
# --------------------------------------------------------------------------- #
class SwipeScreen(Screen):
    def on_pre_enter(self, *_):
        Window.clearcolor = C("grad_top")
        self.build()
        App.get_running_app().show_next()

    def build(self):
        app = App.get_running_app()
        self.clear_widgets()
        root = GradientRoot()

        root.add_widget(pill_button("‹", C("card"),
                                    lambda: setattr(app.sm, "current", "home"),
                                    size_hint=(None, None), size=(dp(46), dp(40)),
                                    pos_hint={"x": 0.04, "top": 0.985},
                                    font_size="20sp"))
        self.counter = Label(text="", color=C("text"), font_size="14sp",
                             bold=True, halign="center", valign="middle",
                             pos_hint={"center_x": 0.5, "top": 0.99},
                             size_hint=(0.78, None), height=dp(40))
        self.counter.bind(size=lambda *a: setattr(self.counter, "text_size",
                                                  self.counter.size))
        root.add_widget(self.counter)

        # Barra de progreso.
        track = Widget(size_hint=(0.9, None), height=dp(6),
                       pos_hint={"center_x": 0.5, "top": 0.945})
        with track.canvas:
            Color(*C("track"))
            self._track_bg = RoundedRectangle(radius=[dp(3)])
            Color(*C("primary"))
            self._track_fg = RoundedRectangle(radius=[dp(3)])
        track.bind(pos=self._sync_track, size=self._sync_track)
        self._track = track
        root.add_widget(track)

        self.card_layer = FloatLayout()
        root.add_widget(self.card_layer)

        # Botones de acción.
        bar = FloatLayout(size_hint=(1, None), height=dp(96),
                          pos_hint={"center_x": 0.5, "y": 0.02})
        self.btn_del = CrossButton(fill=C("danger"),
                                   on_tap=lambda: app.button_decide(False),
                                   diameter=dp(76),
                                   pos_hint={"center_x": 0.26, "center_y": 0.5})
        self.btn_undo = pill_button("Deshacer", C("card"), app.undo,
                                    size_hint=(None, None), size=(dp(110), dp(46)),
                                    pos_hint={"center_x": 0.5, "center_y": 0.5},
                                    font_size="14sp")
        self.btn_keep = CircleButton("check", C("primary"),
                                     lambda: app.button_decide(True),
                                     diameter=dp(76),
                                     pos_hint={"center_x": 0.74, "center_y": 0.5})
        bar.add_widget(self.btn_del)
        bar.add_widget(self.btn_undo)
        bar.add_widget(self.btn_keep)
        root.add_widget(bar)
        self.add_widget(root)

    def _sync_track(self, *_):
        t = self._track
        self._track_bg.pos = t.pos
        self._track_bg.size = t.size
        app = App.get_running_app()
        frac = (app.index / len(app.queue)) if app.queue else 0
        self._track_fg.pos = t.pos
        self._track_fg.size = (t.width * frac, t.height)

    def refresh_progress(self):
        self._sync_track()


# --------------------------------------------------------------------------- #
# Pantalla: Papelera
# --------------------------------------------------------------------------- #
class TrashScreen(Screen):
    def on_pre_enter(self, *_):
        Window.clearcolor = C("grad_top")
        self.build()

    def build(self):
        app = App.get_running_app()
        self.clear_widgets()
        bg = GradientRoot()
        root = BoxLayout(orientation="vertical", padding=dp(20), spacing=dp(12),
                         size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        top = BoxLayout(size_hint_y=None, height=dp(48))
        top.add_widget(pill_button("‹ Inicio", C("card"),
                                   lambda: setattr(app.sm, "current", "home"),
                                   size_hint_x=None, width=dp(110),
                                   font_size="14sp"))
        top.add_widget(Label(text="Papelera", color=C("text"), font_size="20sp",
                             bold=True))
        root.add_widget(top)

        items = media.list_trash(app.trash_dir)
        if not items:
            root.add_widget(Label(text="La papelera está vacía.",
                                  color=C("muted"), font_size="15sp"))
            bg.add_widget(root)
            self.add_widget(bg)
            return
        total = sum(os.path.getsize(p) for p in items if os.path.exists(p))
        root.add_widget(Label(text=f"{len(items)} archivo(s) · "
                              f"{media.human_size(total)}", color=C("muted"),
                              font_size="14sp", size_hint_y=None, height=dp(24)))
        root.add_widget(Widget())
        bar = BoxLayout(size_hint_y=None, height=dp(54), spacing=dp(12))
        bar.add_widget(pill_button("Restaurar todo", C("primary"),
                                   self._restore_all))
        bar.add_widget(pill_button("Vaciar papelera", C("danger"), self._empty))
        root.add_widget(bar)
        bg.add_widget(root)
        self.add_widget(bg)

    def _restore_all(self):
        app = App.get_running_app()
        for p in media.list_trash(app.trash_dir):
            try:
                media.restore(p, app.trash_dir)
            except OSError:
                pass
        self.build()

    def _empty(self):
        app = App.get_running_app()
        media.empty_trash(app.trash_dir)
        self.build()


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #
class FotosApp(App):
    def build(self):
        self.cfg = theme.Cfg(os.path.join(self.user_data_dir, "config.json"))
        self.trash_dir = os.path.join(storage_base(), TRASH_DIRNAME)
        self.queue = []
        self.index = 0
        self.kept = self.deleted = 0
        self.freed = 0
        self.history = []  # [(item, keep, trash_path|None)]
        Window.clearcolor = C("grad_top")
        self.sm = ScreenManager(transition=SlideTransition(duration=0.18))
        self.sm.add_widget(HomeScreen(name="home"))
        self.sm.add_widget(SwipeScreen(name="swipe"))
        self.sm.add_widget(TrashScreen(name="trash"))
        return self.sm

    def on_start(self):
        Clock.schedule_once(lambda *_: request_permissions_android(), 0.5)

    # --- escaneo ----------------------------------------------------------
    def start_review(self):
        overlay = self._loading("Buscando fotos y videos…")
        overlay.open()

        def work():
            kinds = self.cfg.get("kinds", "todos")
            items = media.scan_media(scan_dirs(), exclude_names=[TRASH_DIRNAME],
                                     sort=self.cfg.get("sort", "recientes"))
            if kinds == "fotos":
                items = [m for m in items if not m.is_video]
            elif kinds == "videos":
                items = [m for m in items if m.is_video]
            Clock.schedule_once(lambda *_: self._scan_done(overlay, items), 0)

        threading.Thread(target=work, daemon=True).start()

    def _scan_done(self, overlay, items):
        overlay.dismiss()
        self.queue = items
        self.index = 0
        self.kept = self.deleted = 0
        self.freed = 0
        self.history = []
        if not self.queue:
            self._info("Sin archivos", "No se encontraron fotos ni videos.")
            return
        self.sm.transition = SlideTransition(direction="left", duration=0.18)
        self.sm.current = "swipe"

    # --- swipe ------------------------------------------------------------
    def show_next(self):
        screen = self.sm.get_screen("swipe")
        screen.card_layer.clear_widgets()
        screen.refresh_progress()
        if self.index >= len(self.queue):
            self._finish()
            return
        item = self.queue[self.index]
        screen.counter.text = (f"{self.index + 1} / {len(self.queue)}    "
                               f"conservadas {self.kept} · borradas {self.deleted}")
        self.card = PhotoCard(item, on_decision=self._on_decision)
        screen.card_layer.add_widget(self.card)

    def button_decide(self, keep):
        if getattr(self, "card", None):
            self.card.decide(keep)

    def _on_decision(self, card, keep):
        if card.parent:
            card.parent.remove_widget(card)
        item = self.queue[self.index]
        trash_path = None
        if keep:
            self.kept += 1
        else:
            try:
                trash_path = media.move_to_trash(item.path, self.trash_dir)
                self.deleted += 1
                self.freed += item.size
            except OSError:
                pass
        self.history.append((item, keep, trash_path))
        self.index += 1
        self.show_next()

    def undo(self):
        if not self.history:
            return
        item, keep, trash_path = self.history.pop()
        if not keep and trash_path and os.path.exists(trash_path):
            try:
                media.restore(trash_path, self.trash_dir)
                self.deleted -= 1
                self.freed -= item.size
            except OSError:
                pass
        elif keep:
            self.kept -= 1
        self.index = max(0, self.index - 1)
        self.show_next()

    def _finish(self):
        self._info("¡Terminaste!",
                   f"Conservadas: {self.kept}\nBorradas: {self.deleted}\n"
                   f"Espacio liberado: {media.human_size(self.freed)}",
                   go_home=True)

    # --- popups -----------------------------------------------------------
    def _panel(self, height):
        mv = ModalView(size_hint=(0.84, None), height=height,
                       background_color=(0, 0, 0, 0.55))
        box = BoxLayout(orientation="vertical", padding=dp(18), spacing=dp(12))
        with box.canvas.before:
            Color(*C("card"))
            rect = RoundedRectangle(radius=[dp(18)])
        box.bind(pos=lambda *a: setattr(rect, "pos", box.pos),
                 size=lambda *a: setattr(rect, "size", box.size))
        mv.add_widget(box)
        return mv, box

    def _loading(self, text):
        mv, box = self._panel(dp(120))
        box.add_widget(Label(text=text, color=C("text"), font_size="16sp"))
        mv.auto_dismiss = False
        return mv

    def _info(self, title, message, go_home=False):
        mv, box = self._panel(dp(210))
        box.add_widget(Label(text=title, color=C("text"), font_size="20sp",
                             bold=True, size_hint_y=None, height=dp(32)))
        box.add_widget(Label(text=message, color=C("muted"), font_size="15sp",
                             halign="center"))

        def close():
            mv.dismiss()
            if go_home:
                self.sm.transition = SlideTransition(direction="right", duration=0.18)
                self.sm.current = "home"

        box.add_widget(pill_button("OK", C("primary"), close, size_hint_y=None,
                                   height=dp(48)))
        mv.open()


if __name__ == "__main__":
    FotosApp().run()
