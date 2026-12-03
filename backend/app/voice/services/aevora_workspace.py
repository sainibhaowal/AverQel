"""Tenant- and user-scoped workspace files and session storage for Aevora."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import Settings

_SAFE_SEGMENT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._ -]{0,119}$")


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _sanitize_rel_path(rel_path: str) -> str:
    raw = rel_path.replace("\\", "/").strip().strip("/")
    if not raw or "\x00" in raw:
        raise ValueError("Path must not be empty.")
    parts = [part.strip() for part in raw.split("/") if part.strip()]
    if not parts or len(parts) > 12:
        raise ValueError("Path depth must be between 1 and 12 segments.")
    for part in parts:
        if part in {".", ".."} or not _SAFE_SEGMENT_RE.match(part):
            raise ValueError(
                "Each path segment must be 1-120 characters of letters, digits, space, '.', '_', or '-'."
            )
    return "/".join(parts)


class AevoraWorkspaceService:
    """Manages Aevora's isolated sessions and workspace files per tenant/user."""

    def __init__(self, settings: Settings, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
        base_root = Path(
            getattr(
                settings,
                "storage_local_root",
                Path(tempfile.gettempdir()) / "averqel-storage",
            )
        )
        self.root = base_root / "aevora_workspaces" / str(tenant_id) / str(user_id)
        self.files_dir = self.root / "files"
        self.sessions_path = self.root / "sessions.json"
        self.files_dir.mkdir(parents=True, exist_ok=True)

    def _load_sessions_raw(self) -> list[dict[str, Any]]:
        if not self.sessions_path.exists():
            return []
        try:
            data = json.loads(self.sessions_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save_sessions_raw(self, sessions: list[dict[str, Any]]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.sessions_path.write_text(json.dumps(sessions, indent=2), encoding="utf-8")

    def list_sessions(self) -> list[dict[str, Any]]:
        sessions = self._load_sessions_raw()
        sessions.sort(
            key=lambda s: (bool(s.get("pinned")), str(s.get("updated_at") or "")),
            reverse=True,
        )
        return sessions

    def create_session(
        self,
        *,
        title: str = "New Aevora Session",
        provider_id: str | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        now = _now_iso()
        session: dict[str, Any] = {
            "session_id": str(uuid.uuid4()),
            "title": title.strip() or "New Aevora Session",
            "pinned": False,
            "provider_id": provider_id,
            "model": model,
            "created_at": now,
            "updated_at": now,
            "messages": [],
        }
        sessions = self._load_sessions_raw()
        sessions.insert(0, session)
        self._save_sessions_raw(sessions[:100])
        return session

    def update_session(
        self,
        session_id: str,
        *,
        title: str | None = None,
        pinned: bool | None = None,
        provider_id: str | None = None,
        model: str | None = None,
        messages: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        sessions = self._load_sessions_raw()
        for item in sessions:
            if item.get("session_id") == session_id:
                if title is not None and title.strip():
                    item["title"] = title.strip()[:120]
                if pinned is not None:
                    item["pinned"] = pinned
                if provider_id is not None:
                    item["provider_id"] = provider_id
                if model is not None:
                    item["model"] = model
                if messages is not None:
                    item["messages"] = messages[-200:]
                item["updated_at"] = _now_iso()
                self._save_sessions_raw(sessions)
                return item
        return None

    def delete_session(self, session_id: str) -> bool:
        sessions = self._load_sessions_raw()
        filtered = [s for s in sessions if s.get("session_id") != session_id]
        if len(filtered) == len(sessions):
            return False
        self._save_sessions_raw(filtered)
        return True

    def _resolve_target(self, rel_path: str) -> tuple[Path, str]:
        safe = _sanitize_rel_path(rel_path)
        root_resolved = self.files_dir.resolve()
        target = (root_resolved / safe).resolve()
        if not target.is_relative_to(root_resolved) or target == root_resolved:
            raise ValueError("Invalid workspace path.")
        return target, safe

    def list_files(self) -> list[dict[str, Any]]:
        if not self.files_dir.exists():
            return []
        entries: list[dict[str, Any]] = []
        root_resolved = self.files_dir.resolve()
        for path in sorted(
            root_resolved.rglob("*"), key=lambda p: (not p.is_dir(), p.as_posix().lower())
        ):
            rel = path.relative_to(root_resolved).as_posix()
            parent = path.parent.relative_to(root_resolved).as_posix()
            if parent == ".":
                parent = ""
            stat = path.stat()
            entries.append(
                {
                    "filename": rel,
                    "name": path.name,
                    "kind": "folder" if path.is_dir() else "file",
                    "parent": parent,
                    "size_bytes": 0 if path.is_dir() else stat.st_size,
                    "updated_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
                    "extension": "" if path.is_dir() else path.suffix.lower().lstrip("."),
                }
            )
        return entries

    def create_folder(self, rel_path: str) -> dict[str, Any]:
        target, safe = self._resolve_target(rel_path)
        target.mkdir(parents=True, exist_ok=True)
        stat = target.stat()
        return {
            "filename": safe,
            "name": target.name,
            "kind": "folder",
            "size_bytes": 0,
            "updated_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
            "extension": "",
        }

    def read_file(self, filename: str) -> dict[str, Any] | None:
        target, safe = self._resolve_target(filename)
        if not target.is_file():
            return None
        content = target.read_text(encoding="utf-8", errors="replace")
        stat = target.stat()
        return {
            "filename": safe,
            "name": target.name,
            "content": content,
            "size_bytes": stat.st_size,
            "updated_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
            "extension": target.suffix.lower().lstrip("."),
        }

    def save_file(self, filename: str, content: str) -> dict[str, Any]:
        target, safe = self._resolve_target(filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        stat = target.stat()
        return {
            "filename": safe,
            "name": target.name,
            "content": content,
            "size_bytes": stat.st_size,
            "updated_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
            "extension": target.suffix.lower().lstrip("."),
        }

    def edit_file(self, filename: str, target_text: str, replacement: str) -> dict[str, Any] | None:
        target, safe = self._resolve_target(filename)
        if not target.is_file():
            return None
        content = target.read_text(encoding="utf-8", errors="replace")
        if target_text not in content:
            raise ValueError(f"Target text not found in '{safe}'.")
        updated = content.replace(target_text, replacement, 1)
        return self.save_file(safe, updated)

    def rename_path(self, src_path: str, dst_path: str) -> dict[str, Any] | None:
        src, _ = self._resolve_target(src_path)
        dst, safe_dst = self._resolve_target(dst_path)
        if not src.exists():
            return None
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            raise ValueError(f"Destination '{safe_dst}' already exists.")
        src.rename(dst)
        stat = dst.stat()
        return {
            "filename": safe_dst,
            "name": dst.name,
            "kind": "folder" if dst.is_dir() else "file",
            "size_bytes": 0 if dst.is_dir() else stat.st_size,
            "updated_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
            "extension": "" if dst.is_dir() else dst.suffix.lower().lstrip("."),
        }

    def copy_path(self, src_path: str, dst_path: str) -> dict[str, Any] | None:
        src, _ = self._resolve_target(src_path)
        dst, safe_dst = self._resolve_target(dst_path)
        if not src.exists():
            return None
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            raise ValueError(f"Destination '{safe_dst}' already exists.")
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
        stat = dst.stat()
        return {
            "filename": safe_dst,
            "name": dst.name,
            "kind": "folder" if dst.is_dir() else "file",
            "size_bytes": 0 if dst.is_dir() else stat.st_size,
            "updated_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
            "extension": "" if dst.is_dir() else dst.suffix.lower().lstrip("."),
        }

    def read_file_bytes(self, filename: str) -> tuple[bytes, str] | None:
        target, safe = self._resolve_target(filename)
        if not target.is_file():
            return None
        return target.read_bytes(), target.name

    def save_file_bytes(self, filename: str, content: bytes) -> dict[str, Any]:
        target, safe = self._resolve_target(filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        stat = target.stat()
        return {
            "filename": safe,
            "name": target.name,
            "size_bytes": stat.st_size,
            "updated_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
            "extension": target.suffix.lower().lstrip("."),
        }

    def delete_file(self, filename: str) -> bool:
        target, _ = self._resolve_target(filename)
        if not target.exists():
            return False
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        return True

    def convert_to_pdf_bytes(self, filename: str) -> bytes | None:
        target, _ = self._resolve_target(filename)
        if not target.is_file():
            return None
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        if not soffice:
            return None
        with tempfile.TemporaryDirectory() as tmpdir:
            proc = subprocess.run(
                [soffice, "--headless", "--convert-to", "pdf", "--outdir", tmpdir, str(target)],
                capture_output=True,
                timeout=30,
                check=False,
            )
            if proc.returncode != 0:
                return None
            pdf_files = list(Path(tmpdir).glob("*.pdf"))
            if not pdf_files:
                return None
            return pdf_files[0].read_bytes()

    def extract_preview(self, filename: str, *, ocr: bool = False) -> dict[str, Any] | None:
        target, safe = self._resolve_target(filename)
        if not target.is_file():
            return None
        ext = target.suffix.lower().lstrip(".")
        image_exts = {"png", "jpg", "jpeg", "webp", "gif", "bmp", "tiff", "tif"}
        office_libre_exts = {"odt", "ods", "odp", "doc", "xls", "ppt", "pptx", "rtf"}

        if ext in image_exts:
            text = _ocr_image_file(target) if ocr else ""
            return {
                "filename": safe,
                "extension": ext,
                "kind": "image",
                "ocr_available": shutil.which("tesseract") is not None,
                "text": text,
            }

        if ext == "pdf":
            text = _extract_pdf_text(target, ocr=ocr)
            return {
                "filename": safe,
                "extension": ext,
                "kind": "pdf",
                "ocr_available": shutil.which("tesseract") is not None,
                "text": text,
            }

        if ext == "docx":
            text = _extract_docx_markdown(target)
            return {
                "filename": safe,
                "extension": ext,
                "kind": "markdown",
                "libre_pdf_available": (shutil.which("soffice") or shutil.which("libreoffice"))
                is not None,
                "text": text,
            }

        if ext in {"xlsx", "xlsm"}:
            text = _extract_xlsx_markdown(target)
            return {
                "filename": safe,
                "extension": ext,
                "kind": "markdown",
                "libre_pdf_available": (shutil.which("soffice") or shutil.which("libreoffice"))
                is not None,
                "text": text,
            }

        if ext in office_libre_exts:
            has_libre = (shutil.which("soffice") or shutil.which("libreoffice")) is not None
            return {
                "filename": safe,
                "extension": ext,
                "kind": "libre_pdf" if has_libre else "text",
                "libre_pdf_available": has_libre,
                "text": "" if has_libre else target.read_text(encoding="utf-8", errors="replace"),
            }

        return {
            "filename": safe,
            "extension": ext,
            "kind": "text",
            "text": target.read_text(encoding="utf-8", errors="replace"),
        }


def _ocr_image_file(path: Path) -> str:
    try:
        import pytesseract
        from PIL import Image

        with Image.open(path) as img:
            return str(pytesseract.image_to_string(img) or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _extract_pdf_text(path: Path, *, ocr: bool) -> str:
    chunks: list[str] = []
    if not ocr:
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            for idx, page in enumerate(reader.pages[:30], start=1):
                txt = (page.extract_text() or "").strip()
                if txt:
                    chunks.append(f"### Page {idx}\n{txt}")
        except Exception:  # noqa: BLE001
            chunks = []
        if chunks:
            return "\n\n".join(chunks)

    # Scanned PDF or explicit OCR requested
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        return "\n\n".join(chunks)
    with tempfile.TemporaryDirectory() as tmpdir:
        subprocess.run(
            [pdftoppm, "-png", "-r", "150", "-f", "1", "-l", "10", str(path), f"{tmpdir}/page"],
            capture_output=True,
            timeout=30,
            check=False,
        )
        ocr_pages: list[str] = []
        for idx, img_path in enumerate(sorted(Path(tmpdir).glob("page-*.png")), start=1):
            txt = _ocr_image_file(img_path)
            if txt:
                ocr_pages.append(f"### Page {idx} (OCR)\n{txt}")
        return "\n\n".join(ocr_pages)


def _extract_docx_markdown(path: Path) -> str:
    try:
        from docx import Document

        doc = Document(str(path))
        parts: list[str] = []
        for para in doc.paragraphs:
            txt = para.text.strip()
            if txt:
                parts.append(txt)
        for table in doc.tables:
            rows = [
                [cell.text.strip().replace("\n", " ") for cell in row.cells] for row in table.rows
            ]
            if not rows:
                continue
            header = "| " + " | ".join(rows[0]) + " |"
            sep = "| " + " | ".join("---" for _ in rows[0]) + " |"
            body = ["| " + " | ".join(r) + " |" for r in rows[1:]]
            parts.append("\n".join([header, sep, *body]))
        return "\n\n".join(parts)
    except Exception:  # noqa: BLE001
        return ""


def _extract_xlsx_markdown(path: Path) -> str:
    try:
        import openpyxl

        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        sections: list[str] = []
        for sheet_name in wb.sheetnames[:10]:
            ws = wb[sheet_name]
            rows: list[list[str]] = []
            for row in ws.iter_rows(max_row=60, max_col=20, values_only=True):
                vals = ["" if v is None else str(v) for v in row]
                if any(v.strip() for v in vals):
                    rows.append(vals)
            if not rows:
                continue
            header = "| " + " | ".join(rows[0]) + " |"
            sep = "| " + " | ".join("---" for _ in rows[0]) + " |"
            body = ["| " + " | ".join(r) + " |" for r in rows[1:]]
            sections.append(f"### {sheet_name}\n\n" + "\n".join([header, sep, *body]))
        return "\n\n".join(sections)
    except Exception:  # noqa: BLE001
        return ""
