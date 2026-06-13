"""Detección de archivos duplicados.

Estrategia en cascada (de más barato a más caro), tal como se pidió:

1. Nombre del archivo.
2. Peso (tamaño en bytes).
3. Firma de la "primera página" / primer bloque del contenido.
4. Hash completo (SHA-256) para confirmar que son idénticos byte a byte.

Dos archivos se consideran duplicados SÓLO si coinciden en tamaño y en su
hash completo (idénticos byte a byte). Los pasos previos (nombre, peso,
primera página) se usan como filtros rápidos para no tener que hashear todo.

Este módulo no depende de Kivy ni de Android, así que se puede probar desde
una PC normal con:  python dedup.py /ruta/a/carpeta
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Tuple

# Tamaño de bloque para lecturas incrementales.
_CHUNK = 1024 * 1024  # 1 MB
# Cuánto leemos para la firma de "primera página" cuando no es un PDF parseable.
_FIRST_PAGE_BYTES = 256 * 1024  # 256 KB

# Extensiones que tratamos como imágenes (para mostrar preview directo).
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic", ".heif"}


@dataclass
class FileInfo:
    """Metadatos de un archivo encontrado durante el escaneo."""

    path: str
    size: int
    mtime: float

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def ext(self) -> str:
        return os.path.splitext(self.path)[1].lower()

    @property
    def folder(self) -> str:
        return os.path.dirname(self.path)

    @property
    def is_image(self) -> bool:
        return self.ext in IMAGE_EXTS

    @property
    def is_pdf(self) -> bool:
        return self.ext == ".pdf"


@dataclass
class DuplicateGroup:
    """Conjunto de archivos idénticos.

    `original` es el archivo que se sugiere conservar (el más antiguo) y
    `duplicates` son los candidatos a borrar.
    """

    original: FileInfo
    duplicates: List[FileInfo] = field(default_factory=list)
    # Cómo se detectó el grupo: "nombre" o "contenido".
    reason: str = "contenido"

    @property
    def all_files(self) -> List[FileInfo]:
        return [self.original] + self.duplicates

    @property
    def wasted_bytes(self) -> int:
        return sum(f.size for f in self.duplicates)


# --------------------------------------------------------------------------- #
# Escaneo
# --------------------------------------------------------------------------- #
def iter_files(
    directories: Iterable[str],
    exclude_names: Optional[Iterable[str]] = None,
) -> Iterable[FileInfo]:
    """Recorre recursivamente las carpetas y devuelve FileInfo por archivo.

    Ignora carpetas ocultas (que empiezan con '.') y los nombres en
    `exclude_names` (por ejemplo, la papelera de la propia app).
    """
    exclude = set(exclude_names or [])
    seen_paths: set = set()

    for directory in directories:
        if not directory or not os.path.isdir(directory):
            continue
        for root, dirs, files in os.walk(directory):
            # No bajar a carpetas ocultas ni excluidas.
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in exclude]
            for fname in files:
                if fname.startswith("."):
                    continue
                path = os.path.realpath(os.path.join(root, fname))
                if path in seen_paths:
                    continue
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                if not os.path.isfile(path):
                    continue
                seen_paths.add(path)
                yield FileInfo(path=path, size=st.st_size, mtime=st.st_mtime)


# --------------------------------------------------------------------------- #
# Firmas / hashes
# --------------------------------------------------------------------------- #
def _hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def first_page_signature(info: FileInfo) -> str:
    """Firma de la 'primera página' del archivo.

    - Para PDFs, si PyMuPDF (fitz) está disponible, se hashea el contenido
      renderizado/textual de la primera página real.
    - Si no, se hashea el primer bloque de bytes del archivo (aproximación
      barata y sin dependencias que igual distingue archivos distintos).
    """
    if info.is_pdf:
        sig = _pdf_first_page_signature(info.path)
        if sig is not None:
            return "pdf1:" + sig
    try:
        with open(info.path, "rb") as fh:
            return "raw1:" + _hash_bytes(fh.read(_FIRST_PAGE_BYTES))
    except OSError:
        return "err:" + info.path


def _pdf_first_page_signature(path: str) -> Optional[str]:
    """Hash del contenido de la primera página de un PDF, o None si no se puede."""
    try:
        import fitz  # PyMuPDF
    except Exception:
        return None
    try:
        with fitz.open(path) as doc:
            if doc.page_count == 0:
                return None
            page = doc.load_page(0)
            # Texto + render a baja resolución: robusto ante metadatos distintos.
            text = page.get_text("text").encode("utf-8", "replace")
            pix = page.get_pixmap(matrix=fitz.Matrix(0.5, 0.5))
            return _hash_bytes(text + pix.samples)
    except Exception:
        return None


def full_hash(path: str, progress: Optional[Callable[[int], None]] = None) -> str:
    """SHA-256 del archivo completo, leído por bloques."""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            while True:
                chunk = fh.read(_CHUNK)
                if not chunk:
                    break
                h.update(chunk)
                if progress:
                    progress(len(chunk))
    except OSError:
        return "err:" + path
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# Detección de duplicados
# --------------------------------------------------------------------------- #
def find_duplicates(
    directories: Iterable[str],
    exclude_names: Optional[Iterable[str]] = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> List[DuplicateGroup]:
    """Devuelve los grupos de archivos duplicados encontrados.

    on_progress(mensaje) se llama (opcionalmente) para informar avance.
    """

    def log(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    files = list(iter_files(directories, exclude_names))
    log(f"Encontrados {len(files)} archivos. Analizando…")

    # Paso 1: agrupar por nombre (filtro rápido pedido por el usuario).
    by_name: Dict[str, List[FileInfo]] = {}
    for f in files:
        by_name.setdefault(f.name.lower(), []).append(f)

    # Paso 2/3/4: dentro de TODO el conjunto buscamos duplicados reales por
    # contenido. El nombre nos sirve para marcar el "motivo" del grupo.
    name_dupe_paths = {
        f.path for group in by_name.values() if len(group) > 1 for f in group
    }

    # Agrupar por tamaño (peso). Sólo los tamaños repetidos pueden ser dups.
    by_size: Dict[int, List[FileInfo]] = {}
    for f in files:
        by_size.setdefault(f.size, []).append(f)

    groups: List[DuplicateGroup] = []

    for size, same_size in by_size.items():
        if len(same_size) < 2:
            continue  # tamaño único => no puede haber duplicado

        # Paso 3: firma de primera página para subdividir.
        by_firstpage: Dict[str, List[FileInfo]] = {}
        for f in same_size:
            by_firstpage.setdefault(first_page_signature(f), []).append(f)

        for fp_sig, same_fp in by_firstpage.items():
            if len(same_fp) < 2:
                continue

            # Paso 4: hash completo para confirmar identidad byte a byte.
            by_full: Dict[str, List[FileInfo]] = {}
            for f in same_fp:
                by_full.setdefault(full_hash(f.path), []).append(f)

            for full_sig, identical in by_full.items():
                if len(identical) < 2 or full_sig.startswith("err:"):
                    continue
                # Conservar el más antiguo como "original".
                identical.sort(key=lambda f: f.mtime)
                original = identical[0]
                dupes = identical[1:]
                reason = (
                    "nombre"
                    if all(f.path in name_dupe_paths for f in identical)
                    else "contenido"
                )
                groups.append(
                    DuplicateGroup(original=original, duplicates=dupes, reason=reason)
                )

    # Ordenar: primero los que liberan más espacio.
    groups.sort(key=lambda g: g.wasted_bytes, reverse=True)
    log(f"Detectados {len(groups)} grupos de duplicados.")
    return groups


# --------------------------------------------------------------------------- #
# Utilidades de borrado (mover a papelera, reversible)
# --------------------------------------------------------------------------- #
def move_to_trash(path: str, trash_dir: str) -> str:
    """Mueve un archivo a la papelera de la app (reversible). Devuelve destino."""
    os.makedirs(trash_dir, exist_ok=True)
    base = os.path.basename(path)
    dest = os.path.join(trash_dir, base)
    # Evitar pisar otro archivo con el mismo nombre.
    n = 1
    stem, ext = os.path.splitext(base)
    while os.path.exists(dest):
        dest = os.path.join(trash_dir, f"{stem} ({n}){ext}")
        n += 1
    os.replace(path, dest)
    return dest


def human_size(n: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    f = float(n)
    for u in units:
        if f < 1024 or u == units[-1]:
            return f"{f:.0f} {u}" if u == "B" else f"{f:.1f} {u}"
        f /= 1024
    return f"{f:.1f} TB"


# --------------------------------------------------------------------------- #
# Modo CLI (para probar la lógica desde una PC)
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    import sys

    dirs = sys.argv[1:] or [os.getcwd()]
    print(f"Escaneando: {dirs}")
    result = find_duplicates(dirs, on_progress=print)
    if not result:
        print("\nNo se encontraron duplicados. 🎉")
    total = 0
    for i, g in enumerate(result, 1):
        total += g.wasted_bytes
        print(f"\n[{i}] motivo={g.reason} | se liberarían {human_size(g.wasted_bytes)}")
        print(f"    CONSERVAR: {g.original.path}")
        for d in g.duplicates:
            print(f"    BORRAR   : {d.path}")
    if result:
        print(f"\nEspacio total recuperable: {human_size(total)}")
