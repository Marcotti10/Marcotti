"""Render de la primera página de un PDF, optimizado.

En Android usa el PdfRenderer NATIVO (android.graphics.pdf.PdfRenderer) vía
pyjnius: cero dependencias extra, rápido y liviano. En PC cae a PyMuPDF si
está instalado. Si nada está disponible, devuelve False y la UI muestra un
ícono en lugar de la miniatura.

El resultado se cachea en disco; sólo se vuelve a renderizar si el archivo
cambió (se incluye tamaño y mtime en el nombre de caché).
"""

from __future__ import annotations

import os


def cache_key(src_path: str, cache_dir: str, target_w: int) -> str:
    try:
        st = os.stat(src_path)
        sig = f"{abs(hash(src_path))}_{st.st_size}_{int(st.st_mtime)}_{target_w}"
    except OSError:
        sig = str(abs(hash(src_path)))
    return os.path.join(cache_dir, f"pdfprev_{sig}.png")


def render_pdf_first_page(src_path: str, out_path: str, target_w: int = 420) -> bool:
    """Renderiza la primera página del PDF a un PNG en out_path. True si OK."""
    if os.path.exists(out_path):
        return True
    if _render_android(src_path, out_path, target_w):
        return True
    return _render_fitz(src_path, out_path, target_w)


def _render_android(src: str, out: str, target_w: int) -> bool:
    try:
        from jnius import autoclass
    except Exception:
        return False
    try:
        ParcelFileDescriptor = autoclass("android.os.ParcelFileDescriptor")
        JFile = autoclass("java.io.File")
        PdfRenderer = autoclass("android.graphics.pdf.PdfRenderer")
        PdfPage = autoclass("android.graphics.pdf.PdfRenderer$Page")
        Bitmap = autoclass("android.graphics.Bitmap")
        BitmapConfig = autoclass("android.graphics.Bitmap$Config")
        CompressFormat = autoclass("android.graphics.Bitmap$CompressFormat")
        JFileOutputStream = autoclass("java.io.FileOutputStream")
        Color = autoclass("android.graphics.Color")
        Canvas = autoclass("android.graphics.Canvas")

        fd = ParcelFileDescriptor.open(
            JFile(src), ParcelFileDescriptor.MODE_READ_ONLY
        )
        renderer = PdfRenderer(fd)
        if renderer.getPageCount() < 1:
            renderer.close()
            fd.close()
            return False
        page = renderer.openPage(0)
        pw, ph = page.getWidth(), page.getHeight()
        scale = float(target_w) / float(pw) if pw else 1.0
        w = max(1, int(pw * scale))
        h = max(1, int(ph * scale))
        bmp = Bitmap.createBitmap(w, h, BitmapConfig.ARGB_8888)
        # Fondo blanco (las páginas suelen ser transparentes).
        Canvas(bmp).drawColor(Color.WHITE)
        page.render(bmp, None, None, PdfPage.RENDER_MODE_FOR_DISPLAY)
        page.close()
        stream = JFileOutputStream(out)
        bmp.compress(CompressFormat.PNG, 85, stream)
        stream.flush()
        stream.close()
        bmp.recycle()
        renderer.close()
        fd.close()
        return os.path.exists(out)
    except Exception:
        return False


def _render_fitz(src: str, out: str, target_w: int) -> bool:
    try:
        import fitz  # PyMuPDF (sólo PC)
    except Exception:
        return False
    try:
        with fitz.open(src) as doc:
            if doc.page_count < 1:
                return False
            page = doc.load_page(0)
            zoom = target_w / page.rect.width if page.rect.width else 1.0
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
            pix.save(out)
        return os.path.exists(out)
    except Exception:
        return False
