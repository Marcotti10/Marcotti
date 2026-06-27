import io
from pathlib import Path
from utils.image_extractor import save_image


def _run_to_markdown(run) -> str:
    text = run.text
    if not text:
        return ""
    if run.bold and run.italic:
        return f"***{text}***"
    if run.bold:
        return f"**{text}**"
    if run.italic:
        return f"*{text}*"
    if run.font.name and "Courier" in run.font.name:
        return f"`{text}`"
    return text


def _paragraph_to_markdown(para) -> str:
    style = para.style.name if para.style else ""

    inline_md = "".join(_run_to_markdown(r) for r in para.runs)

    if style == "Heading 1":
        return f"# {inline_md}"
    elif style == "Heading 2":
        return f"## {inline_md}"
    elif style == "Heading 3":
        return f"### {inline_md}"
    elif style == "Heading 4":
        return f"#### {inline_md}"
    elif style == "Heading 5":
        return f"##### {inline_md}"
    elif style == "Heading 6":
        return f"###### {inline_md}"
    elif style in ("List Bullet", "List Bullet 2"):
        return f"- {inline_md}"
    elif style in ("List Number", "List Number 2"):
        return f"1. {inline_md}"
    else:
        return inline_md


def _table_to_markdown(table) -> str:
    rows = []
    for i, row in enumerate(table.rows):
        cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
        rows.append("| " + " | ".join(cells) + " |")
        if i == 0:
            rows.append("| " + " | ".join(["---"] * len(cells)) + " |")
    return "\n".join(rows)


def _extract_images(docx_path: str, images_dir: Path) -> dict[str, str]:
    from docx import Document

    doc = Document(docx_path)
    image_map = {}
    idx = 1

    for rel in doc.part.rels.values():
        if "image" in rel.reltype:
            try:
                img_part = rel.target_part
                img_data = img_part.blob
                ext = img_part.content_type.split("/")[-1].replace("jpeg", "jpg")
                if ext not in ("png", "jpg", "jpeg", "gif", "bmp", "tiff", "webp"):
                    ext = "png"
                fname = save_image(img_data, images_dir, idx, ext)
                image_map[rel.rId] = fname
                idx += 1
            except Exception:
                continue

    return image_map


def convert_docx(docx_path: str, output_dir: Path, log_callback=None) -> Path:
    from docx import Document
    from docx.oxml.ns import qn

    def log(msg):
        if log_callback:
            log_callback(msg)

    docx_path = str(docx_path)
    stem = Path(docx_path).stem
    doc_dir = output_dir / stem
    doc_dir.mkdir(parents=True, exist_ok=True)
    images_dir = doc_dir / "images"

    log("  Extrayendo imágenes...")
    try:
        image_map = _extract_images(docx_path, images_dir)
        log(f"  {len(image_map)} imagen(es) extraída(s).")
    except Exception as e:
        log(f"  Error al extraer imágenes: {e}")
        image_map = {}

    log("  Convirtiendo contenido a Markdown...")
    doc = Document(docx_path)
    md_lines = []

    body = doc.element.body
    for child in body:
        tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag

        if tag == "p":
            from docx.text.paragraph import Paragraph
            para = Paragraph(child, doc)
            text = _paragraph_to_markdown(para)

            drawing_tags = child.findall(f".//{qn('a:blip')}")
            if drawing_tags:
                for blip in drawing_tags:
                    embed = blip.get(qn("r:embed"))
                    if embed and embed in image_map:
                        fname = image_map[embed]
                        md_lines.append(f"![{fname}](images/{fname})")
            elif text.strip():
                md_lines.append(text)

            md_lines.append("")

        elif tag == "tbl":
            from docx.table import Table
            table = Table(child, doc)
            md_lines.append(_table_to_markdown(table))
            md_lines.append("")

    md_content = "\n".join(md_lines)
    md_file = doc_dir / f"{stem}.md"
    md_file.write_text(md_content, encoding="utf-8")

    return doc_dir
