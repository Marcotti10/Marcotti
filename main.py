"""Marcotti Duplicados - buscador de archivos duplicados (estilo Tinder).

Pantallas:
    - Inicio: filtro por tipo, escanear, borrado inteligente, configuración.
    - Swipe: revisión tipo Tinder (izq = conservar, der = borrar) con preview.
    - Configuración: tema claro/oscuro, preview, calidad, papelera.
    - Papelera: restaurar o vaciar lo borrado.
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
    Line,
    PopMatrix,
    PushMatrix,
    Rotate,
    RoundedRectangle,
    Scale,
)
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import FadeTransition, Screen, ScreenManager, SlideTransition
from kivy.uix.scrollview import ScrollView
from kivy.uix.togglebutton import ToggleButton
from kivy.uix.widget import Widget

import appconfig
import dedup
import preview

TRASH_DIRNAME = ".MarcottiDuplicados_Papelera"


# --------------------------------------------------------------------------- #
# Integración con Android (rutas, permisos). Degrada en PC.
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
    return dirs or [base]


def request_storage_permissions() -> None:
    try:
        from android.permissions import request_permissions, Permission

        request_permissions(
            [Permission.READ_EXTERNAL_STORAGE, Permission.WRITE_EXTERNAL_STORAGE]
        )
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
                activity = PythonActivity.mActivity
                intent = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION)
                intent.setData(Uri.parse("package:" + activity.getPackageName()))
                activity.startActivity(intent)
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# Helpers de color/tema (atajos al App)
# --------------------------------------------------------------------------- #
def C(name: str) -> tuple:
    """Color del tema actual."""
    return App.get_running_app().cfg.palette()[name]


def H(name: str) -> str:
    return appconfig.hex_color(C(name))


# --------------------------------------------------------------------------- #
# Widget de previsualización (imagen directa, o primera página de PDF en hilo)
# --------------------------------------------------------------------------- #
class PreviewWidget(BoxLayout):
    def __init__(self, info, **kwargs):
        super().__init__(**kwargs)
        self.info = info
        app = App.get_running_app()
        show_preview = app.cfg.get("preview", True)

        if not show_preview:
            self._add_icon()
            return

        if getattr(info, "is_image", False):
            self.add_widget(Image(source=info.path, fit_mode="contain",
                                  mipmap=True))
        elif getattr(info, "is_pdf", False):
            self._placeholder = Label(text="Cargando PDF…", color=C("muted"),
                                      font_size="14sp")
            self.add_widget(self._placeholder)
            threading.Thread(target=self._load_pdf, daemon=True).start()
        else:
            self._add_icon()

    def _add_icon(self):
        ext = getattr(self.info, "ext", "") or ""
        self.add_widget(Label(text=(ext.upper().lstrip(".") or "ARCHIVO"),
                              font_size="46sp", bold=True, color=C("muted")))

    def _load_pdf(self):
        app = App.get_running_app()
        tw = int(420 * app.cfg.preview_scale())
        out = preview.cache_key(self.info.path, app.user_data_dir, tw)
        ok = preview.render_pdf_first_page(self.info.path, out, target_w=tw)
        Clock.schedule_once(lambda *_: self._show_pdf(out if ok else None), 0)

    def _show_pdf(self, png):
        self.clear_widgets()
        if png:
            self.add_widget(Image(source=png, fit_mode="contain"))
        else:
            self._add_icon()


# --------------------------------------------------------------------------- #
# Tarjeta tipo Tinder con rotación y animaciones
# --------------------------------------------------------------------------- #
class SwipeCard(FloatLayout):
    def __init__(self, info, group, on_decision, **kwargs):
        super().__init__(**kwargs)
        self.info = info
        self.group = group
        self.on_decision = on_decision
        self._touch_origin = None
        self.size_hint = (0.86, 0.70)
        self.pos_hint = {"center_x": 0.5, "center_y": 0.60}

        with self.canvas.before:
            PushMatrix()
            self._rot = Rotate(angle=0, origin=self.center)
            self._scale = Scale(0.92, 0.92, 1, origin=self.center)
            self._bg_color = Color(*C("card"))
            self._bg = RoundedRectangle(radius=[dp(22)])
            self._border_color = Color(0, 0, 0, 0)
            self._border = Line(width=dp(3))
        with self.canvas.after:
            PopMatrix()
        self.bind(pos=self._sync, size=self._sync)

        root = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(8),
                         size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        preview_box = BoxLayout(size_hint_y=0.62)
        preview_box.add_widget(PreviewWidget(info))
        root.add_widget(preview_box)

        root.add_widget(Label(text=info.name, color=C("text"), font_size="18sp",
                              bold=True, shorten=True, shorten_from="center",
                              size_hint_y=None, height=dp(28)))
        meta = (
            f"[color={H('muted')}]Carpeta:[/color] {os.path.basename(info.folder)}    "
            f"[color={H('muted')}]Peso:[/color] {dedup.human_size(info.size)}\n"
            f"[color={H('muted')}]Tipo:[/color] {dedup.categorize(info.ext)}    "
            f"[color={H('muted')}]Coincide por:[/color] {group.reason}"
        )
        root.add_widget(Label(text=meta, markup=True, color=C("text"),
                              font_size="13sp", halign="center", valign="top",
                              size_hint_y=None, height=dp(46)))
        root.add_widget(Label(
            text=f"[color={H('primary')}]Se conserva:[/color] {group.original.name}",
            markup=True, color=C("muted"), font_size="12sp", shorten=True,
            shorten_from="center", size_hint_y=None, height=dp(20)))
        self.add_widget(root)

        self._stamp = Label(text="", markup=True, font_size="32sp", bold=True,
                            opacity=0, pos_hint={"center_x": 0.5, "top": 0.98},
                            size_hint=(1, None), height=dp(48))
        self.add_widget(self._stamp)

        # Animación de entrada (pop + fade).
        self.opacity = 0
        Clock.schedule_once(self._animate_in, 0)

    def _animate_in(self, *_):
        Animation(opacity=1, d=0.18).start(self)
        Animation(x=1.0, y=1.0, d=0.22, t="out_back").start(self._scale)

    def _sync(self, *_):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._border.rounded_rectangle = (self.x, self.y, self.width,
                                          self.height, dp(22))
        self._rot.origin = self.center
        self._scale.origin = self.center

    # --- gestos ------------------------------------------------------------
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
        self._rot.angle = max(-16, min(16, -dx / 18.0))
        self._update_hint(dx)
        return True

    def on_touch_up(self, touch):
        if not self._touch_origin:
            return super().on_touch_up(touch)
        ox, _oy, cx, _cy = self._touch_origin
        dx = touch.x - ox
        self._touch_origin = None
        threshold = self.width * 0.30
        if dx > threshold:
            self._fly_out(delete=True)
        elif dx < -threshold:
            self._fly_out(delete=False)
        else:
            self._reset()
        return True

    def _update_hint(self, dx):
        t = self.width * 0.30
        if dx > dp(15):
            self._stamp.text = f"[color={H('danger')}]BORRAR  >>[/color]"
            self._stamp.opacity = min(1.0, dx / t)
            self._border_color.rgba = C("danger")
        elif dx < dp(-15):
            self._stamp.text = f"[color={H('primary')}]<<  CONSERVAR[/color]"
            self._stamp.opacity = min(1.0, -dx / t)
            self._border_color.rgba = C("primary")
        else:
            self._stamp.opacity = 0
            self._border_color.rgba = (0, 0, 0, 0)

    def _reset(self):
        self._border_color.rgba = (0, 0, 0, 0)
        self._stamp.opacity = 0
        Animation(center_x=self.parent.center_x,
                  center_y=self.parent.center_y + dp(20), d=0.18,
                  t="out_quad").start(self)
        Animation(angle=0, d=0.18).start(self._rot)

    def _fly_out(self, delete: bool):
        target_x = self.parent.width * (1.7 if delete else -0.7)
        end_angle = -28 if delete else 28
        anim = Animation(center_x=target_x, opacity=0, d=0.30, t="in_quad")
        anim.bind(on_complete=lambda *_: self.on_decision(self, delete))
        anim.start(self)
        Animation(angle=end_angle, d=0.30).start(self._rot)

    def decide(self, delete: bool):
        self._fly_out(delete=delete)


# --------------------------------------------------------------------------- #
# Widgets de UI reutilizables
# --------------------------------------------------------------------------- #
def round_button(text, color, on_press, **kw):
    btn = Button(text=text, background_normal="", background_color=color,
                 color=(1, 1, 1, 1), font_size=kw.pop("font_size", "16sp"),
                 bold=True, **kw)
    btn.bind(on_release=lambda *_: on_press())
    return btn


def loading_overlay(text="Trabajando…"):
    mv = ModalView(size_hint=(0.8, None), height=dp(140), auto_dismiss=False,
                   background_color=(0, 0, 0, 0.4))
    box = BoxLayout(orientation="vertical", padding=dp(20), spacing=dp(10))
    with box.canvas.before:
        Color(*C("surface"))
        rect = RoundedRectangle(radius=[dp(16)])
    box.bind(pos=lambda *a: setattr(rect, "pos", box.pos),
             size=lambda *a: setattr(rect, "size", box.size))
    lbl = Label(text=text, color=C("text"), font_size="16sp")
    box.add_widget(lbl)
    mv.add_widget(box)
    mv._label = lbl
    return mv


def confirm_dialog(title, message, on_yes, yes_text="Sí", yes_color=None):
    mv = ModalView(size_hint=(0.86, None), height=dp(220),
                   background_color=(0, 0, 0, 0.5))
    box = BoxLayout(orientation="vertical", padding=dp(18), spacing=dp(12))
    with box.canvas.before:
        Color(*C("surface"))
        rect = RoundedRectangle(radius=[dp(16)])
    box.bind(pos=lambda *a: setattr(rect, "pos", box.pos),
             size=lambda *a: setattr(rect, "size", box.size))
    box.add_widget(Label(text=title, color=C("text"), font_size="18sp",
                         bold=True, size_hint_y=None, height=dp(30)))
    box.add_widget(Label(text=message, color=C("muted"), font_size="14sp",
                         halign="center"))
    bar = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(12))
    bar.add_widget(round_button("Cancelar", C("surface"), mv.dismiss))

    def yes():
        mv.dismiss()
        on_yes()

    bar.add_widget(round_button(yes_text, yes_color or C("danger"), yes))
    box.add_widget(bar)
    mv.add_widget(box)
    return mv


# --------------------------------------------------------------------------- #
# Pantalla: Inicio
# --------------------------------------------------------------------------- #
class HomeScreen(Screen):
    def on_pre_enter(self, *_):
        self.build()

    def build(self):
        app = App.get_running_app()
        Window.clearcolor = C("bg")
        self.clear_widgets()
        root = BoxLayout(orientation="vertical", padding=dp(18), spacing=dp(12))

        # Cabecera.
        header = BoxLayout(size_hint_y=None, height=dp(48))
        header.add_widget(Label(text="Marcotti Duplicados", color=C("text"),
                                font_size="22sp", bold=True, halign="left",
                                valign="middle"))
        header.add_widget(round_button("Config", C("surface"),
                                       lambda: setattr(app.sm, "current", "settings"),
                                       size_hint_x=None, width=dp(90),
                                       font_size="14sp"))
        root.add_widget(header)

        root.add_widget(Label(text="Filtrá por tipo de archivo y revisá los "
                              "duplicados de Descargas y Documentos.",
                              color=C("muted"), font_size="14sp", halign="center",
                              size_hint_y=None, height=dp(40)))

        # Chips de filtro.
        root.add_widget(Label(text="Tipo de archivo:", color=C("muted"),
                              font_size="13sp", halign="left", size_hint_y=None,
                              height=dp(22)))
        self.chips = {}
        grid = GridLayout(cols=3, spacing=dp(8), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        active = set(app.cfg.get("categories", ["Todos"]))
        for cat in ["Todos"] + dedup.CATEGORY_ORDER:
            tb = ToggleButton(text=cat, size_hint_y=None, height=dp(44),
                              background_normal="", background_down="",
                              color=(1, 1, 1, 1), font_size="14sp",
                              state="down" if cat in active else "normal")
            tb.background_color = C("primary") if cat in active else C("surface")
            tb.bind(on_release=self._on_chip)
            self.chips[cat] = tb
            grid.add_widget(tb)
        root.add_widget(grid)

        root.add_widget(Widget())  # espaciador

        # Acciones.
        root.add_widget(round_button("Escanear y revisar", C("primary"),
                                     app.start_scan_review, size_hint_y=None,
                                     height=dp(56), font_size="17sp"))
        root.add_widget(round_button("Borrado inteligente (100% iguales)",
                                     C("accent"), app.start_smart_delete,
                                     size_hint_y=None, height=dp(52),
                                     font_size="15sp"))

        # Papelera info.
        n = len(dedup.list_trash(app.trash_dir))
        root.add_widget(round_button(f"Ver papelera ({n})", C("surface"),
                                     lambda: app.open_trash("home"),
                                     size_hint_y=None, height=dp(46),
                                     font_size="14sp"))
        self.add_widget(root)

    def _on_chip(self, chip):
        app = App.get_running_app()
        if chip.text == "Todos":
            for cat, tb in self.chips.items():
                tb.state = "down" if cat == "Todos" else "normal"
        else:
            self.chips["Todos"].state = "normal"
            if all(tb.state == "normal" for c, tb in self.chips.items()
                   if c != "Todos"):
                self.chips["Todos"].state = "down"
        # Refrescar colores y guardar selección.
        selected = [c for c, tb in self.chips.items() if tb.state == "down"]
        if not selected:
            selected = ["Todos"]
            self.chips["Todos"].state = "down"
        for cat, tb in self.chips.items():
            tb.background_color = C("primary") if tb.state == "down" else C("surface")
        app.cfg.set("categories", selected)


# --------------------------------------------------------------------------- #
# Pantalla: Swipe
# --------------------------------------------------------------------------- #
class SwipeScreen(Screen):
    def on_pre_enter(self, *_):
        Window.clearcolor = C("bg")
        self.build()
        App.get_running_app().show_next_card()

    def build(self):
        self.clear_widgets()
        root = FloatLayout()
        app = App.get_running_app()

        root.add_widget(round_button("< Inicio", C("surface"),
                                     lambda: setattr(app.sm, "current", "home"),
                                     size_hint=(None, None), size=(dp(96), dp(38)),
                                     pos_hint={"x": 0.03, "top": 0.99},
                                     font_size="13sp"))
        self.header = Label(text="", color=C("muted"), font_size="14sp",
                            size_hint=(1, None), height=dp(34),
                            pos_hint={"center_x": 0.5, "top": 0.99})
        root.add_widget(self.header)

        self.card_layer = FloatLayout(size_hint=(1, 1))
        root.add_widget(self.card_layer)

        bar = BoxLayout(size_hint=(0.9, None), height=dp(62), spacing=dp(18),
                        pos_hint={"center_x": 0.5, "y": 0.03})
        bar.add_widget(round_button("<  Conservar", C("primary"),
                                    lambda: app.button_decide(False)))
        bar.add_widget(round_button("Borrar  >", C("danger"),
                                    lambda: app.button_decide(True)))
        root.add_widget(bar)
        self.add_widget(root)


# --------------------------------------------------------------------------- #
# Pantalla: Configuración
# --------------------------------------------------------------------------- #
class SettingsScreen(Screen):
    def on_pre_enter(self, *_):
        Window.clearcolor = C("bg")
        self.build()

    def build(self):
        app = App.get_running_app()
        self.clear_widgets()
        root = BoxLayout(orientation="vertical", padding=dp(18), spacing=dp(10))

        header = BoxLayout(size_hint_y=None, height=dp(48))
        header.add_widget(round_button("< Inicio", C("surface"),
                                       lambda: setattr(app.sm, "current", "home"),
                                       size_hint_x=None, width=dp(96),
                                       font_size="13sp"))
        header.add_widget(Label(text="Configuración", color=C("text"),
                                font_size="20sp", bold=True))
        root.add_widget(header)

        def row(label, control):
            r = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(10))
            r.add_widget(Label(text=label, color=C("text"), font_size="15sp",
                               halign="left", valign="middle"))
            r.add_widget(control)
            return r

        # Tema.
        theme_name = "Oscuro" if app.cfg.get("theme") == "dark" else "Claro"
        root.add_widget(row("Tema", round_button(
            theme_name, C("accent"), self._toggle_theme,
            size_hint_x=None, width=dp(120), font_size="14sp")))

        # Preview on/off.
        pv = app.cfg.get("preview", True)
        root.add_widget(row("Previsualizar archivos", round_button(
            "Sí" if pv else "No", C("primary") if pv else C("surface"),
            self._toggle_preview, size_hint_x=None, width=dp(120),
            font_size="14sp")))

        # Calidad de preview.
        q = app.cfg.get("preview_quality", "media")
        root.add_widget(row("Calidad de preview", round_button(
            q.capitalize(), C("surface"), self._cycle_quality,
            size_hint_x=None, width=dp(120), font_size="14sp")))

        # Confirmar borrado inteligente.
        sc = app.cfg.get("smart_confirm", True)
        root.add_widget(row("Confirmar borrado inteligente", round_button(
            "Sí" if sc else "No", C("primary") if sc else C("surface"),
            self._toggle_confirm, size_hint_x=None, width=dp(120),
            font_size="14sp")))

        root.add_widget(Widget())
        n = len(dedup.list_trash(app.trash_dir))
        root.add_widget(round_button(f"Ver papelera ({n})", C("accent"),
                                     lambda: app.open_trash("settings"),
                                     size_hint_y=None, height=dp(50)))
        root.add_widget(Label(
            text="Lo que borrás se mueve a una papelera y se puede restaurar.\n"
                 "Marcotti Duplicados · v2.0",
            color=C("muted"), font_size="12sp", halign="center",
            size_hint_y=None, height=dp(50)))
        self.add_widget(root)

    def _toggle_theme(self):
        App.get_running_app().cfg.toggle_theme()
        self.build()
        Window.clearcolor = C("bg")

    def _toggle_preview(self):
        app = App.get_running_app()
        app.cfg.set("preview", not app.cfg.get("preview", True))
        self.build()

    def _cycle_quality(self):
        app = App.get_running_app()
        order = ["baja", "media", "alta"]
        cur = app.cfg.get("preview_quality", "media")
        app.cfg.set("preview_quality", order[(order.index(cur) + 1) % 3])
        self.build()

    def _toggle_confirm(self):
        app = App.get_running_app()
        app.cfg.set("smart_confirm", not app.cfg.get("smart_confirm", True))
        self.build()


# --------------------------------------------------------------------------- #
# Pantalla: Papelera
# --------------------------------------------------------------------------- #
class TrashScreen(Screen):
    def on_pre_enter(self, *_):
        Window.clearcolor = C("bg")
        self.build()

    def build(self):
        app = App.get_running_app()
        self.clear_widgets()
        root = BoxLayout(orientation="vertical", padding=dp(16), spacing=dp(10))

        header = BoxLayout(size_hint_y=None, height=dp(48))
        back = "settings" if app._trash_from == "settings" else "home"
        header.add_widget(round_button("< Atrás", C("surface"),
                                       lambda: setattr(app.sm, "current", back),
                                       size_hint_x=None, width=dp(96),
                                       font_size="13sp"))
        header.add_widget(Label(text="Papelera", color=C("text"),
                                font_size="20sp", bold=True))
        root.add_widget(header)

        items = dedup.list_trash(app.trash_dir)
        if not items:
            root.add_widget(Label(text="La papelera está vacía.",
                                  color=C("muted"), font_size="15sp"))
            self.add_widget(root)
            return

        total = dedup.human_size(sum(it.size for it in items))
        root.add_widget(Label(text=f"{len(items)} archivo(s) · {total}",
                              color=C("muted"), font_size="13sp",
                              size_hint_y=None, height=dp(22)))

        scroll = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(8), size_hint_y=None, padding=(0, dp(4)))
        grid.bind(minimum_height=grid.setter("height"))
        for it in items:
            grid.add_widget(self._trash_row(it))
        scroll.add_widget(grid)
        root.add_widget(scroll)

        bar = BoxLayout(size_hint_y=None, height=dp(54), spacing=dp(12))
        bar.add_widget(round_button("Restaurar todo", C("primary"),
                                    self._restore_all))
        bar.add_widget(round_button("Vaciar papelera", C("danger"),
                                    self._empty))
        root.add_widget(bar)
        self.add_widget(root)

    def _trash_row(self, item):
        app = App.get_running_app()
        r = BoxLayout(size_hint_y=None, height=dp(54), spacing=dp(8), padding=(dp(8), 0))
        with r.canvas.before:
            Color(*C("surface"))
            rect = RoundedRectangle(radius=[dp(10)])
        r.bind(pos=lambda *a: setattr(rect, "pos", r.pos),
               size=lambda *a: setattr(rect, "size", r.size))
        info = BoxLayout(orientation="vertical")
        info.add_widget(Label(text=item.name, color=C("text"), font_size="14sp",
                              shorten=True, shorten_from="center", halign="left",
                              valign="middle"))
        info.add_widget(Label(text=dedup.human_size(item.size), color=C("muted"),
                              font_size="11sp", halign="left", valign="middle"))
        r.add_widget(info)
        r.add_widget(round_button("Restaurar", C("primary"),
                                  lambda: self._restore(item),
                                  size_hint_x=None, width=dp(100), font_size="12sp"))
        r.add_widget(round_button("X", C("danger"),
                                  lambda: self._delete_one(item),
                                  size_hint_x=None, width=dp(44), font_size="14sp"))
        return r

    def _restore(self, item):
        app = App.get_running_app()
        try:
            dedup.restore_from_trash(item.path, app.trash_dir)
        except OSError:
            pass
        self.build()

    def _delete_one(self, item):
        try:
            os.remove(item.path)
        except OSError:
            pass
        self.build()

    def _restore_all(self):
        app = App.get_running_app()
        for it in dedup.list_trash(app.trash_dir):
            try:
                dedup.restore_from_trash(it.path, app.trash_dir)
            except OSError:
                pass
        self.build()

    def _empty(self):
        app = App.get_running_app()
        dlg = confirm_dialog(
            "Vaciar papelera",
            "Se borrarán definitivamente todos los archivos. "
            "Esto no se puede deshacer.",
            self._do_empty, yes_text="Vaciar")
        dlg.open()

    def _do_empty(self):
        app = App.get_running_app()
        dedup.empty_trash(app.trash_dir)
        self.build()


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #
class DuplicadosApp(App):
    def build(self):
        self.cfg = appconfig.AppConfig(os.path.join(self.user_data_dir, "config.json"))
        self.trash_dir = os.path.join(target_directories()[0], TRASH_DIRNAME)
        self.queue = []
        self.index = 0
        self.deleted = self.kept = 0
        self.freed = 0
        self._trash_from = "home"
        Window.clearcolor = C("bg")

        self.sm = ScreenManager(transition=SlideTransition(duration=0.2))
        self.sm.add_widget(HomeScreen(name="home"))
        self.sm.add_widget(SwipeScreen(name="swipe"))
        self.sm.add_widget(SettingsScreen(name="settings"))
        self.sm.add_widget(TrashScreen(name="trash"))
        return self.sm

    def on_start(self):
        Clock.schedule_once(lambda *_: request_storage_permissions(), 0.5)

    def open_trash(self, origin="home"):
        self._trash_from = origin
        self.sm.current = "trash"

    # --- escaneo ----------------------------------------------------------
    def _allowed_exts(self):
        return dedup.categories_to_exts(self.cfg.get("categories", ["Todos"]))

    def _scan(self, done_callback):
        overlay = loading_overlay("Escaneando…")
        overlay.open()

        def work():
            def prog(msg):
                Clock.schedule_once(lambda *_: setattr(overlay._label, "text", msg), 0)

            groups = dedup.find_duplicates(
                target_directories(), exclude_names=[TRASH_DIRNAME],
                on_progress=prog, allowed_exts=self._allowed_exts())
            Clock.schedule_once(lambda *_: (overlay.dismiss(),
                                            done_callback(groups)), 0)

        threading.Thread(target=work, daemon=True).start()

    def start_scan_review(self):
        def done(groups):
            self.groups = groups
            self.queue = [(d, g) for g in groups for d in g.duplicates]
            self.index = 0
            self.deleted = self.kept = 0
            self.freed = 0
            if not self.queue:
                self._info_popup("Sin duplicados",
                                 "No se encontraron duplicados con este filtro.")
                return
            self.sm.transition = SlideTransition(direction="left", duration=0.2)
            self.sm.current = "swipe"
        self._scan(done)

    def start_smart_delete(self):
        def done(groups):
            dupes = [d for g in groups for d in g.duplicates]
            if not dupes:
                self._info_popup("Sin duplicados",
                                 "No hay archivos 100% repetidos con este filtro.")
                return
            total = dedup.human_size(sum(d.size for d in dupes))
            msg = (f"Se encontraron {len(dupes)} archivos 100% idénticos.\n"
                   f"Se moverán a la papelera y liberarás {total}.")
            if self.cfg.get("smart_confirm", True):
                confirm_dialog("Borrado inteligente", msg,
                               lambda: self._do_smart_delete(dupes),
                               yes_text="Borrar", yes_color=C("accent")).open()
            else:
                self._do_smart_delete(dupes)
        self._scan(done)

    def _do_smart_delete(self, dupes):
        overlay = loading_overlay("Borrando…")
        overlay.open()

        def work():
            freed = count = 0
            for d in dupes:
                try:
                    dedup.move_to_trash(d.path, self.trash_dir)
                    count += 1
                    freed += d.size
                except OSError:
                    pass
            Clock.schedule_once(lambda *_: (
                overlay.dismiss(),
                self._info_popup("Listo",
                                 f"Borrados {count} archivos.\n"
                                 f"Liberaste {dedup.human_size(freed)}.")), 0)

        threading.Thread(target=work, daemon=True).start()

    # --- swipe ------------------------------------------------------------
    def show_next_card(self):
        screen = self.sm.get_screen("swipe")
        screen.card_layer.clear_widgets()
        if self.index >= len(self.queue):
            self._finish_review()
            return
        info, group = self.queue[self.index]
        screen.header.text = (f"{self.index + 1} / {len(self.queue)}   ·   "
                              f"borrados: {self.deleted}   conservados: {self.kept}")
        self.card = SwipeCard(info, group, on_decision=self._on_decision)
        screen.card_layer.add_widget(self.card)

    def button_decide(self, delete):
        if getattr(self, "card", None):
            self.card.decide(delete)

    def _on_decision(self, card, delete):
        card.parent.remove_widget(card)
        if delete:
            try:
                dedup.move_to_trash(card.info.path, self.trash_dir)
                self.deleted += 1
                self.freed += card.info.size
            except OSError:
                pass
        else:
            self.kept += 1
        self.index += 1
        self.show_next_card()

    def _finish_review(self):
        self._info_popup("¡Listo!",
                         f"Borrados: {self.deleted}\nConservados: {self.kept}\n"
                         f"Espacio liberado: {dedup.human_size(self.freed)}",
                         go_home=True)

    # --- popups -----------------------------------------------------------
    def _info_popup(self, title, message, go_home=False):
        mv = ModalView(size_hint=(0.84, None), height=dp(200),
                       background_color=(0, 0, 0, 0.5))
        box = BoxLayout(orientation="vertical", padding=dp(18), spacing=dp(12))
        with box.canvas.before:
            Color(*C("surface"))
            rect = RoundedRectangle(radius=[dp(16)])
        box.bind(pos=lambda *a: setattr(rect, "pos", box.pos),
                 size=lambda *a: setattr(rect, "size", box.size))
        box.add_widget(Label(text=title, color=C("text"), font_size="19sp",
                             bold=True, size_hint_y=None, height=dp(30)))
        box.add_widget(Label(text=message, color=C("muted"), font_size="14sp",
                             halign="center"))

        def close():
            mv.dismiss()
            if go_home:
                self.sm.transition = SlideTransition(direction="right", duration=0.2)
                self.sm.current = "home"

        box.add_widget(round_button("OK", C("primary"), close,
                                    size_hint_y=None, height=dp(48)))
        mv.add_widget(box)
        mv.bind(on_dismiss=lambda *_: (go_home and setattr(self.sm, "current", "home")))
        mv.open()


if __name__ == "__main__":
    DuplicadosApp().run()
