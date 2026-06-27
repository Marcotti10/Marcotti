import io
import re
from pathlib import Path
from utils.image_extractor import save_image


def _extract_text_pdfplumber(pdf_path: str) -> list[dict]:
    import pdfplumber

    pages_data = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages, 1):
            page_info = {"page": page_num, "blocks": []}

            tables = page.find_tables()
            table_bboxes = [t.bbox for t in tables]

            for table in tables:
                data = table.extract()
                if data:
                    page_info["blocks"].append({"type": "table", "data": data})

            chars = page.chars
            if chars:
                font_sizes = [c["size"] for c in chars if c.get("size")]
                if font_sizes:
                    max_size = max(font_sizes)
                    avg_size = sum(font_sizes) / len(font_sizes)

                    text_outside_tables = _get_text_outside_tables(page, table_bboxes)
                    lines = text_outside_tables.strip().split("\n")
                    for line in lines:
                        line = line.strip()
                        if not line:
                            continue
                        line_chars = [c for c in chars if line[:10] in c.get("text", "")]
                        size = line_chars[0]["size"] if line_chars else avg_size
                        if size >= max_size * 0.9:
                            block_type = "h1"
                        elif size >= avg_size * 1.2:
                            block_type = "h2"
                        else:
                            block_type = "paragraph"
                        page_info["blocks"].append({"type": block_type, "text": line})
            else:
                text = page.extract_text() or ""
                if text.strip():
                    for line in text.strip().split("\n"):
                        if line.strip():
                            page_info["blocks"].append({"type": "paragraph", "text": line.strip()})

            pages_data.append(page_info)
    return pages_data


def _get_text_outside_tables(page, table_bboxes):
    if not table_bboxes:
        return page.extract_text() or ""

    cropped_texts = []
    prev_y = 0
    sorted_bboxes = sorted(table_bboxes, key=lambda b: b[1])
    for bbox in sorted_bboxes:
        x0, top, x1, bottom = bbox
        if prev_y < top:
            region = page.within_bbox((0, prev_y, page.width, top))
            text = region.extract_text() or ""
            cropped_texts.append(text)
        prev_y = bottom
    if prev_y < page.height:
        region = page.within_bbox((0, prev_y, page.width, page.height))
        text = region.extract_text() or ""
        cropped_texts.append(text)
    return "\n".join(cropped_texts)


def _extract_text_pdfminer(pdf_path: str) -> str:
    from pdfminer.high_level import extract_text
    return extract_text(pdf_path) or ""


def _apply_ocr(pdf_path: str) -> str:
    import pytesseract
    from pdf2image import convert_from_path

    pages = convert_from_path(pdf_path, dpi=300)
    texts = []
    for page in pages:
        text = pytesseract.image_to_string(page)
        texts.append(text)
    return "\n\n".join(texts)


def _table_to_markdown(table_data: list[list]) -> str:
    if not table_data:
        return ""
    rows = []
    header = table_data[0]
    header = [str(cell or "").replace("\n", " ") for cell in header]
    rows.append("| " + " | ".join(header) + " |")
    rows.append("| " + " | ".join(["---"] * len(header)) + " |")
    for row in table_data[1:]:
        cells = [str(cell or "").replace("\n", " ") for cell in row]
        while len(cells) < len(header):
            cells.append("")
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def _extract_images(pdf_path: str, images_dir: Path) -> list[str]:
    return _extract_images_pdfplumber(pdf_path, images_dir)


def _extract_images_pdfplumber(pdf_path: str, images_dir: Path) -> list[str]:
    try:
        import pdfplumber
        from PIL import Image

        extracted = []
        idx = 1
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                for img_obj in page.images:
                    try:
                        page_image = page.to_image(resolution=150)
                        x0 = img_obj["x0"]
                        top = img_obj["top"]
                        x1 = img_obj["x1"]
                        bottom = img_obj["bottom"]

                        pil_img = page_image.original
                        scale_x = pil_img.width / page.width
                        scale_y = pil_img.height / page.height
                        crop_box = (
                            int(x0 * scale_x),
                            int(top * scale_y),
                            int(x1 * scale_x),
                            int(bottom * scale_y),
                        )
                        if crop_box[2] > crop_box[0] and crop_box[3] > crop_box[1]:
                            cropped = pil_img.crop(crop_box)
                            buf = io.BytesIO()
                            cropped.save(buf, format="PNG")
                            fname = save_image(buf.getvalue(), images_dir, idx, "png")
                            extracted.append(fname)
                            idx += 1
                    except Exception:
                        continue
        return extracted
    except Exception:
        return []


def convert_pdf(pdf_path: str, output_dir: Path, log_callback=None) -> Path:
    def log(msg):
        if log_callback:
            log_callback(msg)

    pdf_path = str(pdf_path)
    stem = Path(pdf_path).stem
    doc_dir = output_dir / stem
    doc_dir.mkdir(parents=True, exist_ok=True)
    images_dir = doc_dir / "images"

    md_lines = []
    images_found = []

    log("  Extrayendo texto con pdfplumber...")
    try:
        pages_data = _extract_text_pdfplumber(pdf_path)
        has_text = any(
            block.get("text", "").strip() or block.get("type") == "table"
            for page in pages_data
            for block in page["blocks"]
        )

        if not has_text:
            log("  PDF sin texto seleccionable, aplicando OCR...")
            try:
                ocr_text = _apply_ocr(pdf_path)
                for line in ocr_text.split("\n"):
                    if line.strip():
                        md_lines.append(line.strip())
                        md_lines.append("")
            except Exception as e:
                log(f"  OCR falló: {e}. Intentando pdfminer...")
                text = _extract_text_pdfminer(pdf_path)
                for line in text.split("\n"):
                    if line.strip():
                        md_lines.append(line.strip())
                        md_lines.append("")
        else:
            for page_info in pages_data:
                for block in page_info["blocks"]:
                    btype = block.get("type")
                    if btype == "h1":
                        md_lines.append(f"# {block['text']}")
                        md_lines.append("")
                    elif btype == "h2":
                        md_lines.append(f"## {block['text']}")
                        md_lines.append("")
                    elif btype == "table":
                        md_lines.append(_table_to_markdown(block["data"]))
                        md_lines.append("")
                    else:
                        md_lines.append(block.get("text", ""))
                        md_lines.append("")

    except Exception as e:
        log(f"  pdfplumber falló ({e}), usando pdfminer...")
        try:
            text = _extract_text_pdfminer(pdf_path)
            for line in text.split("\n"):
                if line.strip():
                    md_lines.append(line.strip())
                    md_lines.append("")
        except Exception as e2:
            log(f"  pdfminer también falló: {e2}")

    log("  Extrayendo imágenes...")
    try:
        images_found = _extract_images(pdf_path, images_dir)
        log(f"  {len(images_found)} imagen(es) extraída(s).")
    except Exception as e:
        log(f"  Error al extraer imágenes: {e}")

    for fname in images_found:
        md_lines.append(f"![{fname}](images/{fname})")
        md_lines.append("")

    md_content = "\n".join(md_lines)
    md_file = doc_dir / f"{stem}.md"
    md_file.write_text(md_content, encoding="utf-8")

    return doc_dir
