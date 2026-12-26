from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path
from typing import Iterable

logger = logging.getLogger(__name__)

ALLOWED_UPLOADS = {
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    ".webp": ("image/webp", b"RIFF"),
    ".pdf": ("application/pdf", b"%PDF-"),
}


class InvalidUpload(ValueError):
    pass


class FileStorage:
    def __init__(self, static_dir: Path, report_upload_dir: Path, max_upload_bytes: int) -> None:
        self.static_dir = static_dir
        self.report_upload_dir = report_upload_dir
        self.max_upload_bytes = max_upload_bytes
        self.detection_dir = static_dir / "detections"

    @staticmethod
    def clean_filename(filename: str) -> str:
        basename = re.split(r"[/\\]", filename)[-1]
        suffix = Path(basename).suffix.lower()
        stem = Path(basename).stem
        clean_stem = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-_")[:80] or "evidence"
        return f"{clean_stem}{suffix}"

    def _validate(self, filename: str, content_type: str, content: bytes) -> str:
        extension = Path(filename).suffix.lower()
        expected = ALLOWED_UPLOADS.get(extension)
        if expected is None or content_type.lower() != expected[0]:
            raise InvalidUpload("Evidence must be a JPEG, PNG, WebP image, or PDF.")
        if not content:
            raise InvalidUpload("Uploaded evidence files cannot be empty.")
        if len(content) > self.max_upload_bytes:
            raise InvalidUpload(f"Each uploaded file must be at most {self.max_upload_bytes} bytes.")
        signature = expected[1]
        if not content.startswith(signature):
            raise InvalidUpload("The uploaded file content does not match its file type.")
        if extension == ".webp" and content[8:12] != b"WEBP":
            raise InvalidUpload("The uploaded WebP file is invalid.")
        return extension

    def save_detection_image(self, detection_id: str, filename: str, content_type: str, content: bytes) -> str:
        extension = self._validate(filename, content_type, content)
        if extension == ".pdf":
            raise InvalidUpload("A detection image must be JPEG, PNG, or WebP.")
        self.detection_dir.mkdir(parents=True, exist_ok=True)
        destination = self.detection_dir / f"{detection_id}{extension}"
        with destination.open("xb") as image_file:
            image_file.write(content)
        return destination.relative_to(self.static_dir).as_posix()

    def validate_detection_image(self, filename: str, content_type: str, content: bytes) -> None:
        extension = self._validate(filename, content_type, content)
        if extension == ".pdf":
            raise InvalidUpload("A detection image must be JPEG, PNG, or WebP.")

    def resolve_detection_image(self, relative_path: str) -> Path:
        root = self.static_dir.resolve()
        candidate = (root / relative_path).resolve()
        if not candidate.is_relative_to(root):
            raise ValueError("Stored detection image path is outside the static directory.")
        return candidate

    def save_report_files(
        self,
        report_id: str,
        files: Iterable[tuple[str, str, bytes]],
    ) -> list[str]:
        report_dir = self.report_upload_dir / report_id
        report_dir.mkdir(parents=True, exist_ok=False)
        saved: list[str] = []
        try:
            for index, (filename, content_type, content) in enumerate(files, start=1):
                self._validate(filename, content_type, content)
                safe_name = self.clean_filename(filename)
                stored_name = f"{index:02d}-{safe_name}"
                destination = report_dir / stored_name
                with destination.open("xb") as evidence_file:
                    evidence_file.write(content)
                saved.append(destination.relative_to(self.report_upload_dir).as_posix())
            return saved
        except Exception:
            self.remove_report_files(report_id)
            raise

    def remove_report_files(self, report_id: str) -> None:
        root = self.report_upload_dir.resolve()
        report_dir = (root / report_id).resolve()
        if not report_dir.is_relative_to(root):
            raise ValueError("Report upload path is outside the report upload directory.")
        if report_dir.exists():
            shutil.rmtree(report_dir)
