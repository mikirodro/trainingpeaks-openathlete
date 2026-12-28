"""Convierte adjuntos en algo que OpenAthlete puede mostrar: imágenes JPEG y texto."""
import io

import pypdfium2 as pdfium
from PIL import Image

MAX_PAGES = 20
MAX_BYTES = 5 * 1024 * 1024


def _jpeg(image):
    image = image.convert("RGB")
    for quality, side in ((85, 2000), (70, 1600), (55, 1200)):
        copy = image.copy()
        copy.thumbnail((side, side))
        out = io.BytesIO()
        copy.save(out, "JPEG", quality=quality)
        if out.tell() <= MAX_BYTES:
            return out.getvalue()
    raise ValueError("Imagen demasiado grande")


def images(path):
    """Lista de JPEG: una por página de PDF, o la propia imagen."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        pdf = pdfium.PdfDocument(path)
        try:
            return [_jpeg(pdf[i].render(scale=1.6).to_pil()) for i in range(min(len(pdf), MAX_PAGES))]
        finally:
            pdf.close()
    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        with Image.open(path) as image:
            return [_jpeg(image)]
    return []


def text(path, limit=3000):
    if path.suffix.lower() != ".pdf":
        return ""
    pdf = pdfium.PdfDocument(path)
    try:
        pages = (pdf[i].get_textpage().get_text_range() for i in range(min(len(pdf), MAX_PAGES)))
        out = "\n".join(line.strip() for page in pages for line in page.splitlines() if line.strip())
    finally:
        pdf.close()
    return out if len(out) <= limit else out[:limit].rstrip() + "…"
