"""Allegati Slack (immagini e file) da passare all'agente.

Slack mette i file del messaggio in `event["files"]`; per scaricarli serve il
bot token e lo scope `files:read`. Le immagini vengono passate come `Image`
(vision), i PDF / Excel / Word / testo vengono convertiti in testo.
"""

import io
import re
import zipfile
import xml.etree.ElementTree as ET

import httpx
from agno.media import Image
from PIL import Image as PILImage
from pypdf import PdfReader

from wiki_assistant.config import SLACK_BOT_TOKEN

MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_TEXT_CHARS = 12000
MAX_IMAGES = 3
MAX_FILES = 5


def _ext(name: str) -> str:
    return (name.rsplit(".", 1)[-1] if "." in name else "").lower()


async def _download(url: str) -> bytes | None:
    if not url or not SLACK_BOT_TOKEN:
        return None
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
            response = await client.get(
                url, headers={"Authorization": f"Bearer {SLACK_BOT_TOKEN}"}
            )
            if response.status_code != 200:
                print(f"[slack] download allegato: HTTP {response.status_code}", flush=True)
                return None
            return response.content
    except Exception as exc:
        print(f"[slack] download allegato: {exc}", flush=True)
        return None


def _shrink_image(data: bytes, mime: str) -> tuple[bytes, str]:
    """Riduce le immagini troppo grandi (risparmia token di vision)."""
    try:
        image = PILImage.open(io.BytesIO(data))
        image.load()
        if max(image.size) > 1600:
            image.thumbnail((1600, 1600))
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        out = io.BytesIO()
        image.save(out, format="JPEG", quality=85)
        return out.getvalue(), "image/jpeg"
    except Exception:
        return data, mime or "image/png"


def _pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        parts = []
        for page in reader.pages[:15]:
            parts.append(page.extract_text() or "")
        return "\n".join(parts).strip()
    except Exception as exc:
        return f"(PDF non leggibile: {exc})"


_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _xlsx_text(data: bytes, max_chars: int = MAX_TEXT_CHARS) -> str:
    """Estrae i valori da un .xlsx senza librerie esterne (zip + XML)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall(f"{_NS}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{_NS}t")))
        lines: list[str] = []
        sheets = sorted(
            n
            for n in zf.namelist()
            if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
        )
        for sheet in sheets:
            root = ET.fromstring(zf.read(sheet))
            for row in root.iter(f"{_NS}row"):
                values = []
                for cell in row.iter(f"{_NS}c"):
                    ctype = cell.get("t")
                    v = cell.find(f"{_NS}v")
                    if ctype == "s" and v is not None:
                        try:
                            values.append(shared[int(v.text)])
                        except Exception:
                            values.append("")
                    elif ctype == "inlineStr":
                        values.append(
                            "".join(t.text or "" for t in cell.iter(f"{_NS}t"))
                        )
                    elif v is not None and v.text:
                        values.append(v.text)
                    else:
                        values.append("")
                if any(values):
                    lines.append("\t".join(values))
            lines.append("")
        text = "\n".join(lines).strip()
        return text[:max_chars]
    except Exception as exc:
        return f"(Excel non leggibile: {exc})"


def _docx_text(data: bytes, max_chars: int = MAX_TEXT_CHARS) -> str:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
        xml = re.sub(r"</w:p>", "\n", xml)
        text = re.sub(r"<[^>]+>", "", xml)
        return text.strip()[:max_chars]
    except Exception as exc:
        return f"(Word non leggibile: {exc})"


def _plain_text(data: bytes, max_chars: int = MAX_TEXT_CHARS) -> str:
    return data.decode("utf-8", errors="ignore").strip()[:max_chars]


async def collect(event: dict) -> tuple[list[Image], list[str]]:
    """Scarica gli allegati dell'evento Slack.

    Ritorna (immagini per la vision, note testuali da aggiungere alla domanda).
    """
    files = event.get("files") or []
    images: list[Image] = []
    notes: list[str] = []
    if not isinstance(files, list) or not files:
        return images, notes

    for item in files[:MAX_FILES]:
        if not isinstance(item, dict):
            continue
        if item.get("mode") == "tombstone":
            continue
        name = str(item.get("name") or "allegato")
        mime = str(item.get("mimetype") or "").lower()
        size = int(item.get("size") or 0)
        ext = _ext(name)

        if size > MAX_FILE_BYTES:
            notes.append(f"[Allegato '{name}': troppo grande ({size // 1024 // 1024} MB), non caricato]")
            continue

        url = item.get("url_private_download") or item.get("url_private") or ""
        data = await _download(str(url))
        if not data:
            notes.append(f"[Allegato '{name}': non sono riuscito a scaricarlo]")
            continue

        is_image = mime.startswith("image/") or ext in ("png", "jpg", "jpeg", "gif", "webp", "bmp")
        if is_image:
            if len(images) < MAX_IMAGES:
                data, mime = _shrink_image(data, mime)
                images.append(Image(content=data, mime_type=mime))
            else:
                notes.append(f"[Allegato '{name}': immagine ignorata (massimo {MAX_IMAGES})]")
            continue

        if mime == "application/pdf" or ext == "pdf":
            notes.append(f"[Allegato PDF '{name}']\n{_pdf_text(data)}")
        elif ext == "xlsx" or "spreadsheetml" in mime:
            notes.append(f"[Allegato Excel '{name}' (foglio di lavoro)]\n{_xlsx_text(data)}")
        elif ext == "docx" or "wordprocessingml" in mime:
            notes.append(f"[Allegato Word '{name}']\n{_docx_text(data)}")
        elif mime.startswith("text/") or ext in (
            "txt", "md", "csv", "json", "log", "yaml", "yml", "xml", "html", "sql", "py", "js", "ts", "css",
        ):
            notes.append(f"[Allegato '{name}']\n{_plain_text(data)}")
        else:
            notes.append(f"[Allegato '{name}' ({mime or ext or 'tipo sconosciuto'}) non supportato]")

    return images, notes
