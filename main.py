import sys
import subprocess
import importlib
import os
import json
import threading
import tempfile
import shutil
from pathlib import Path

REQUIRED_PACKAGES = [
    ("pdfplumber", "pdfplumber"),
    ("pdfminer", "pdfminer.six"),
    ("pdf2image", "pdf2image"),
    ("pytesseract", "pytesseract"),
    ("docx", "python-docx"),
    ("PIL", "Pillow"),
    ("tkinterdnd2", "tkinterdnd2"),
]

def ensure_dependencies():
    missing = []
    for module, pkg in REQUIRED_PACKAGES:
        try:
            importlib.import_module(module)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f"Instalando dependencias faltantes: {', '.join(missing)}")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet"] + missing)

ensure_dependencies()

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except ImportError:
    HAS_DND = False

CONFIG_FILE = Path.home() / ".doc2md_config.json"


def load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text())
        except Exception:
            pass
    return {}


def save_config(cfg: dict) -> None:
    try:
        CONFIG_FILE.write_text(json.dumps(cfg, indent=2))
    except Exception:
        pass


def check_system_tools(log_fn):
    missing = []
    if not shutil.which("pdfimages") and not shutil.which("gs"):
        missing.append("poppler-utils")
    if not shutil.which("tesseract"):
        missing.append("tesseract-ocr")
    if missing:
        msg = (
            "Herramientas del sistema no encontradas: " + ", ".join(missing) + "\n"
            "Para PDFs escaneados (OCR) instala:\n"
            "  Ubuntu/Debian: sudo apt install poppler-utils tesseract-ocr\n"
            "  macOS:         brew install poppler tesseract\n"
            "  Windows:       instala Poppler y Tesseract desde sus sitios oficiales\n"
        )
        log_fn(msg)


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Doc → Markdown Converter")
        self.root.minsize(600, 500)
        self.root.resizable(True, True)

        self.cfg = load_config()
        self.files: list[str] = []
        self.output_format = tk.StringVar(value="folder")
        self.dest_folder = tk.StringVar(value=self.cfg.get("last_dest", str(Path.home())))
        self.converting = False

        self._build_ui()
        check_system_tools(self.log)

    def _build_ui(self):
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        main = ttk.Frame(root, padding=10)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(3, weight=1)

        # Drop zone / file picker
        drop_frame = ttk.LabelFrame(main, text="Archivos de entrada (.pdf / .docx)", padding=8)
        drop_frame.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        drop_frame.columnconfigure(0, weight=1)

        if HAS_DND:
            self.drop_label = tk.Label(
                drop_frame,
                text="Arrastra aquí tus archivos PDF / DOCX\no haz clic en 'Agregar archivos'",
                relief="groove",
                bg="#f0f0f0",
                height=4,
                cursor="hand2",
            )
            self.drop_label.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
            self.drop_label.drop_target_register(DND_FILES)
            self.drop_label.dnd_bind("<<Drop>>", self._on_drop)
        else:
            ttk.Label(
                drop_frame,
                text="Haz clic en 'Agregar archivos' para seleccionar PDF / DOCX",
            ).grid(row=0, column=0, columnspan=2, pady=(0, 6))

        ttk.Button(drop_frame, text="Agregar archivos", command=self._pick_files).grid(
            row=1, column=0, sticky="w"
        )
        ttk.Button(drop_frame, text="Limpiar lista", command=self._clear_files).grid(
            row=1, column=1, sticky="e"
        )

        self.file_listbox = tk.Listbox(drop_frame, height=4, selectmode=tk.EXTENDED)
        self.file_listbox.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))

        # Destination
        dest_frame = ttk.LabelFrame(main, text="Carpeta de destino", padding=8)
        dest_frame.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        dest_frame.columnconfigure(0, weight=1)

        ttk.Entry(dest_frame, textvariable=self.dest_folder).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ttk.Button(dest_frame, text="Seleccionar", command=self._pick_dest).grid(row=0, column=1)

        # Output format
        fmt_frame = ttk.LabelFrame(main, text="Formato de salida", padding=8)
        fmt_frame.grid(row=2, column=0, sticky="ew", pady=(0, 8))

        ttk.Radiobutton(fmt_frame, text="Carpeta", variable=self.output_format, value="folder").pack(
            side="left", padx=(0, 16)
        )
        ttk.Radiobutton(fmt_frame, text="ZIP", variable=self.output_format, value="zip").pack(side="left")

        # Log area
        log_frame = ttk.LabelFrame(main, text="Estado / Log", padding=8)
        log_frame.grid(row=3, column=0, sticky="nsew", pady=(0, 8))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = scrolledtext.ScrolledText(log_frame, state="disabled", height=10, wrap="word")
        self.log_text.grid(row=0, column=0, sticky="nsew")
        self.log_text.tag_config("ok", foreground="green")
        self.log_text.tag_config("err", foreground="red")
        self.log_text.tag_config("info", foreground="#333333")

        # Progress bar + Convert button
        bottom = ttk.Frame(main)
        bottom.grid(row=4, column=0, sticky="ew")
        bottom.columnconfigure(0, weight=1)

        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.convert_btn = ttk.Button(bottom, text="Convertir", command=self._start_conversion)
        self.convert_btn.grid(row=0, column=1)

    # ── helpers ──────────────────────────────────────────────────────────────

    def log(self, msg: str, tag: str = "info"):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n", tag)
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _on_drop(self, event):
        raw = event.data
        paths = self.root.tk.splitlist(raw)
        self._add_files(paths)

    def _pick_files(self):
        paths = filedialog.askopenfilenames(
            title="Seleccionar archivos",
            filetypes=[("Documentos", "*.pdf *.docx"), ("PDF", "*.pdf"), ("Word", "*.docx")],
        )
        self._add_files(paths)

    def _add_files(self, paths):
        for p in paths:
            p = str(p).strip('"').strip("'")
            ext = Path(p).suffix.lower()
            if ext in (".pdf", ".docx") and p not in self.files:
                self.files.append(p)
                self.file_listbox.insert("end", Path(p).name)

    def _clear_files(self):
        self.files.clear()
        self.file_listbox.delete(0, "end")

    def _pick_dest(self):
        folder = filedialog.askdirectory(title="Seleccionar carpeta de destino")
        if folder:
            self.dest_folder.set(folder)

    # ── conversion ───────────────────────────────────────────────────────────

    def _start_conversion(self):
        if self.converting:
            return
        if not self.files:
            messagebox.showwarning("Sin archivos", "Agrega al menos un archivo PDF o DOCX.")
            return
        dest = self.dest_folder.get().strip()
        if not dest or not Path(dest).is_dir():
            messagebox.showwarning("Destino inválido", "Selecciona una carpeta de destino válida.")
            return

        self.converting = True
        self.convert_btn.configure(state="disabled")
        self.progress["value"] = 0
        self.progress["maximum"] = len(self.files)

        cfg = self.cfg
        cfg["last_dest"] = dest
        save_config(cfg)

        t = threading.Thread(target=self._run_conversion, args=(list(self.files), dest), daemon=True)
        t.start()

    def _run_conversion(self, files: list[str], dest: str):
        from converters.pdf_converter import convert_pdf
        from converters.docx_converter import convert_docx
        from utils.packager import package_as_folder, package_as_zip, open_folder

        dest_path = Path(dest)
        tmp_dir = Path(tempfile.mkdtemp(prefix="doc2md_"))

        ok = 0
        fail = 0
        last_output = None

        for i, fpath in enumerate(files, 1):
            fname = Path(fpath).name
            self.root.after(0, lambda m=f"\n[{i}/{len(files)}] Procesando: {fname}": self.log(m))

            try:
                ext = Path(fpath).suffix.lower()
                def cb(msg, _f=fname):
                    self.root.after(0, lambda m=msg: self.log(m))

                if ext == ".pdf":
                    doc_dir = convert_pdf(fpath, tmp_dir, log_callback=cb)
                elif ext == ".docx":
                    doc_dir = convert_docx(fpath, tmp_dir, log_callback=cb)
                else:
                    raise ValueError(f"Extensión no soportada: {ext}")

                fmt = self.output_format.get()
                if fmt == "zip":
                    out = package_as_zip(doc_dir, dest_path)
                else:
                    out = package_as_folder(doc_dir, dest_path)

                last_output = out
                ok += 1
                self.root.after(0, lambda m=f"  ✓ {fname} → {out.name}": self.log(m, "ok"))

            except Exception as e:
                fail += 1
                self.root.after(0, lambda m=f"  ✗ {fname}: {e}": self.log(m, "err"))

            self.root.after(0, lambda v=i: self._update_progress(v))

        shutil.rmtree(tmp_dir, ignore_errors=True)

        summary = f"\nResultado: {ok} convertido(s) correctamente, {fail} fallido(s)."
        tag = "ok" if fail == 0 else ("err" if ok == 0 else "info")
        self.root.after(0, lambda: self.log(summary, tag))
        self.root.after(0, lambda: self._finish_conversion(last_output, dest_path))

    def _update_progress(self, value):
        self.progress["value"] = value

    def _finish_conversion(self, last_output, dest_path):
        self.converting = False
        self.convert_btn.configure(state="normal")
        if last_output and messagebox.askyesno(
            "Conversión completa", "¿Abrir la carpeta de destino?"
        ):
            from utils.packager import open_folder
            open_folder(dest_path)


def main():
    if HAS_DND:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()

    app = App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
