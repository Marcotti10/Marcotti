"""Escaneo de fotos y videos + miniaturas nativas + papelera reversible.

No depende de Kivy. En Android genera miniaturas con las APIs nativas
(BitmapFactory para imágenes con corrección de orientación EXIF, y
MediaMetadataRetriever para el primer cuadro de los videos). En PC cae a
mostrar la imagen directamente.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic",
              ".heif", ".tiff", ".dng"}
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm",
              ".3gp", ".m4v", ".mts", ".m2ts"}

# Carpetas que NO queremos recorrer (datos de apps, ocultas, etc.).
SKIP_DIRS = {"Android"}


@dataclass
class MediaItem:
    path: str
    size: int
    mtime: float
    kind: str  # "image" | "video"

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def folder(self) -> str:
        return os.path.dirname(self.path)

    @property
    def ext(self) -> str:
        return os.path.splitext(self.path)[1].lower()

    @property
    def is_video(self) -> bool:
        return self.kind == "video"


def _kind_for(ext: str) -> Optional[str]:
    ext = ext.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    return None


def scan_media(directories: Iterable[str],
               exclude_names: Optional[Iterable[str]] = None,
               sort: str = "recientes") -> List[MediaItem]:
    """Devuelve todas las fotos y videos encontrados.

    sort: "recientes" (más nuevos primero), "antiguos", "grandes".
    """
    exclude = set(exclude_names or []) | SKIP_DIRS
    seen: set = set()
    items: List[MediaItem] = []
    for directory in directories:
        if not directory or not os.path.isdir(directory):
            continue
        for root, dirs, files in os.walk(directory):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in exclude]
            for fname in files:
                if fname.startswith("."):
                    continue
                kind = _kind_for(os.path.splitext(fname)[1])
                if not kind:
                    continue
                path = os.path.realpath(os.path.join(root, fname))
                if path in seen:
                    continue
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                seen.add(path)
                items.append(MediaItem(path=path, size=st.st_size,
                                       mtime=st.st_mtime, kind=kind))

    if sort == "antiguos":
        items.sort(key=lambda m: m.mtime)
    elif sort == "grandes":
        items.sort(key=lambda m: m.size, reverse=True)
    else:  # recientes
        items.sort(key=lambda m: m.mtime, reverse=True)
    return items


# --------------------------------------------------------------------------- #
# Miniaturas (nativas en Android, con caché)
# --------------------------------------------------------------------------- #
def cache_path(src: str, cache_dir: str, target: int) -> str:
    try:
        st = os.stat(src)
        sig = f"{abs(hash(src))}_{st.st_size}_{int(st.st_mtime)}_{target}"
    except OSError:
        sig = str(abs(hash(src)))
    return os.path.join(cache_dir, f"thumb_{sig}.jpg")


def make_thumbnail(item: MediaItem, out: str, target: int = 720) -> bool:
    """Genera una miniatura en `out`. True si quedó disponible."""
    if os.path.exists(out):
        return True
    if item.is_video:
        return _android_video_thumb(item.path, out, target)
    return _android_image_thumb(item.path, out, target)


def _android_image_thumb(src: str, out: str, target: int) -> bool:
    try:
        from jnius import autoclass
    except Exception:
        return False
    try:
        BitmapFactory = autoclass("android.graphics.BitmapFactory")
        Options = autoclass("android.graphics.BitmapFactory$Options")
        Bitmap = autoclass("android.graphics.Bitmap")
        CompressFormat = autoclass("android.graphics.Bitmap$CompressFormat")
        FileOutputStream = autoclass("java.io.FileOutputStream")
        Matrix = autoclass("android.graphics.Matrix")
        ExifInterface = autoclass("android.media.ExifInterface")

        opts = Options()
        opts.inJustDecodeBounds = True
        BitmapFactory.decodeFile(src, opts)
        w, h = opts.outWidth, opts.outHeight
        sample = 1
        while w // (sample * 2) >= target and h // (sample * 2) >= target:
            sample *= 2
        opts2 = Options()
        opts2.inSampleSize = sample
        bmp = BitmapFactory.decodeFile(src, opts2)
        if bmp is None:
            return False
        # Corregir orientación según EXIF.
        try:
            exif = ExifInterface(src)
            orient = exif.getAttributeInt("Orientation", 1)
            deg = {6: 90, 3: 180, 8: 270}.get(orient, 0)
            if deg:
                m = Matrix()
                m.postRotate(deg)
                bmp = Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(),
                                          bmp.getHeight(), m, True)
        except Exception:
            pass
        stream = FileOutputStream(out)
        bmp.compress(CompressFormat.JPEG, 86, stream)
        stream.flush()
        stream.close()
        bmp.recycle()
        return os.path.exists(out)
    except Exception:
        return False


def _android_video_thumb(src: str, out: str, target: int) -> bool:
    try:
        from jnius import autoclass
    except Exception:
        return False
    try:
        MediaMetadataRetriever = autoclass("android.media.MediaMetadataRetriever")
        Bitmap = autoclass("android.graphics.Bitmap")
        CompressFormat = autoclass("android.graphics.Bitmap$CompressFormat")
        FileOutputStream = autoclass("java.io.FileOutputStream")
        Matrix = autoclass("android.graphics.Matrix")

        mmr = MediaMetadataRetriever()
        mmr.setDataSource(src)
        bmp = mmr.getFrameAtTime(1_000_000)  # ~1 s
        if bmp is None:
            bmp = mmr.getFrameAtTime(0)
        rot = 0
        try:
            rot = int(mmr.extractMetadata(24) or 0)  # KEY_VIDEO_ROTATION = 24
        except Exception:
            rot = 0
        mmr.release()
        if bmp is None:
            return False
        # Escalar manteniendo proporción.
        w, h = bmp.getWidth(), bmp.getHeight()
        scale = float(target) / max(1, max(w, h))
        if scale < 1:
            bmp = Bitmap.createScaledBitmap(bmp, max(1, int(w * scale)),
                                            max(1, int(h * scale)), True)
        if rot:
            m = Matrix()
            m.postRotate(rot)
            bmp = Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(),
                                      bmp.getHeight(), m, True)
        stream = FileOutputStream(out)
        bmp.compress(CompressFormat.JPEG, 86, stream)
        stream.flush()
        stream.close()
        bmp.recycle()
        return os.path.exists(out)
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# Papelera reversible
# --------------------------------------------------------------------------- #
_MANIFEST = ".restore_manifest.json"


def _mpath(trash: str) -> str:
    return os.path.join(trash, _MANIFEST)


def _load(trash: str) -> Dict[str, str]:
    try:
        with open(_mpath(trash), "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _save(trash: str, data: Dict[str, str]) -> None:
    try:
        with open(_mpath(trash), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
    except OSError:
        pass


def _unique(folder: str, base: str) -> str:
    dest = os.path.join(folder, base)
    n = 1
    stem, ext = os.path.splitext(base)
    while os.path.exists(dest):
        dest = os.path.join(folder, f"{stem} ({n}){ext}")
        n += 1
    return dest


def move_to_trash(path: str, trash: str) -> str:
    os.makedirs(trash, exist_ok=True)
    dest = _unique(trash, os.path.basename(path))
    os.replace(path, dest)
    man = _load(trash)
    man[os.path.basename(dest)] = path
    _save(trash, man)
    return dest


def restore(trash_path: str, trash: str) -> str:
    man = _load(trash)
    fname = os.path.basename(trash_path)
    original = man.get(fname) or os.path.join(os.path.dirname(trash), fname)
    os.makedirs(os.path.dirname(original), exist_ok=True)
    dest = _unique(os.path.dirname(original), os.path.basename(original))
    os.replace(trash_path, dest)
    man.pop(fname, None)
    _save(trash, man)
    return dest


def list_trash(trash: str) -> List[str]:
    if not os.path.isdir(trash):
        return []
    return [os.path.join(trash, f) for f in os.listdir(trash)
            if f != _MANIFEST and os.path.isfile(os.path.join(trash, f))]


def empty_trash(trash: str) -> None:
    if os.path.isdir(trash):
        shutil.rmtree(trash, ignore_errors=True)


def human_size(n: int) -> str:
    f = float(n)
    for u in ["B", "KB", "MB", "GB", "TB"]:
        if f < 1024 or u == "TB":
            return f"{f:.0f} {u}" if u == "B" else f"{f:.1f} {u}"
        f /= 1024
    return f"{f:.1f} TB"


if __name__ == "__main__":
    import sys
    dirs = sys.argv[1:] or [os.getcwd()]
    media = scan_media(dirs)
    print(f"{len(media)} archivos de medios encontrados")
    for m in media[:20]:
        print(f"  [{m.kind}] {m.name} ({human_size(m.size)})")
