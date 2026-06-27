import os
import shutil
from pathlib import Path


def save_image(image_data: bytes, output_dir: Path, index: int, ext: str = "png") -> str:
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = f"image_{index:03d}.{ext}"
    filepath = output_dir / filename
    with open(filepath, "wb") as f:
        f.write(image_data)
    return filename


def extract_pdf_images_via_pdf2image(pdf_path: str, output_dir: Path) -> list[str]:
    try:
        import pdfplumber
        from PIL import Image
        import io

        extracted = []
        with pdfplumber.open(pdf_path) as pdf:
            idx = 1
            for page in pdf.pages:
                for img in page.images:
                    try:
                        x0, top, x1, bottom = img["x0"], img["top"], img["x1"], img["bottom"]
                        cropped = page.within_bbox((x0, top, x1, bottom)).to_image(resolution=150)
                        buf = io.BytesIO()
                        cropped.save(buf, format="PNG")
                        fname = save_image(buf.getvalue(), output_dir, idx, "png")
                        extracted.append(fname)
                        idx += 1
                    except Exception:
                        continue
        return extracted
    except Exception:
        return []


def check_system_tools() -> dict[str, bool]:
    tools = {}
    tools["pdfimages"] = shutil.which("pdfimages") is not None
    tools["tesseract"] = shutil.which("tesseract") is not None
    return tools
