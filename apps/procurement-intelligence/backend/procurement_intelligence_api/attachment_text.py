from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import unquote, urlparse

import rarfile
import requests
from docx import Document
from pypdf import PdfReader

from procurement_intelligence_api.content_fetch import download_public_bytes
from procurement_intelligence_api.lecai import clean_value, normalize_text


MAX_ATTACHMENT_BYTES = 30 * 1024 * 1024
MAX_TOTAL_ATTACHMENT_BYTES = 80 * 1024 * 1024
MAX_ARCHIVE_EXPANDED_BYTES = 80 * 1024 * 1024
MAX_ARCHIVE_FILES = 100
MAX_ARCHIVE_DEPTH = 2
MAX_PDF_PAGES = 500
MAX_EXTRACTED_CHARS = 2_000_000
PDF_SYMBOL_REPLACEMENTS = {
    "\uf0a8": "☐",
    "\uf0fe": "☑",
}

TEXT_EXTENSIONS = {
    ".csv", ".htm", ".html", ".ini", ".json", ".log", ".md", ".rtf",
    ".text", ".txt", ".xml", ".yaml", ".yml",
}
NAME_KEYS = ("urlName", "fileName", "filename", "name", "attachmentName", "title")
URL_KEYS = ("url", "fileUrl", "downloadUrl", "bidUrl", "sourceUrl")


@dataclass(frozen=True)
class AttachmentReference:
    name: str
    url: str


@dataclass
class ExtractionResult:
    text: str
    errors: list[str]

    @property
    def complete(self) -> bool:
        return not self.errors


@dataclass
class AttachmentBatchResult:
    text: str
    complete: bool
    count: int
    errors: list[str]


def _as_collection(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return []
    if isinstance(value, dict):
        return [value]
    return value if isinstance(value, list) else []


def _attachment_name(item: dict, url: str, index: int) -> str:
    for key in NAME_KEYS:
        value = clean_value(item.get(key))
        if isinstance(value, str) and value.strip():
            return os.path.basename(value.strip().replace("\\", "/"))
    basename = os.path.basename(unquote(urlparse(url).path))
    return basename or f"附件{index}"


def extract_attachment_references(detail: dict) -> list[AttachmentReference]:
    candidates = []
    for key in ("fileUrlInfoList", "attachmentList", "attachments", "fileList", "fileUrl"):
        candidates.extend(_as_collection(detail.get(key)))

    references = []
    seen_urls = set()
    for index, item in enumerate(candidates, start=1):
        if not isinstance(item, dict):
            continue
        url = next(
            (
                str(item.get(key) or "").strip()
                for key in URL_KEYS
                if str(item.get(key) or "").strip().startswith(("http://", "https://"))
            ),
            "",
        )
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        references.append(AttachmentReference(_attachment_name(item, url, index), url))
    return references


def _clean_extracted_text(value: str) -> str:
    text = str(value or "").replace("\x00", "")
    for encoded, decoded in PDF_SYMBOL_REPLACEMENTS.items():
        text = text.replace(encoded, decoded)
    normalized = normalize_text(text)
    return normalized if isinstance(normalized, str) else ""


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030", "utf-16", "utf-16-le", "utf-16-be"):
        try:
            value = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if value:
            return value
    return data.decode("utf-8", errors="replace")


def _bounded_result(text: str, errors: list[str]) -> ExtractionResult:
    cleaned = _clean_extracted_text(text)
    if len(cleaned) > MAX_EXTRACTED_CHARS:
        cleaned = cleaned[:MAX_EXTRACTED_CHARS]
        errors.append("提取文本超过长度上限，已截断")
    if not cleaned and not errors:
        errors.append("未提取到可识别文本，文件可能是扫描件或图片")
    return ExtractionResult(cleaned, errors)


def _extract_pdf(data: bytes) -> ExtractionResult:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                return ExtractionResult("", [f"PDF 已加密：{exc}"])
        if len(reader.pages) > MAX_PDF_PAGES:
            return ExtractionResult("", [f"PDF 页数超过 {MAX_PDF_PAGES} 页上限"])
        pages = []
        for page_number, page in enumerate(reader.pages, start=1):
            try:
                value = page.extract_text() or ""
            except Exception as exc:
                return ExtractionResult("\n\n".join(pages), [f"PDF 第 {page_number} 页提取失败：{exc}"])
            if value.strip():
                pages.append(value)
        return _bounded_result("\n\n".join(pages), [])
    except Exception as exc:
        return ExtractionResult("", [f"PDF 解析失败：{exc}"])


def _extract_docx(data: bytes) -> ExtractionResult:
    try:
        document = Document(io.BytesIO(data))
        parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
        for table in document.tables:
            for row in table.rows:
                value = "\t".join(cell.text.strip() for cell in row.cells)
                if value.strip():
                    parts.append(value)
        for section in document.sections:
            for container in (section.header, section.footer):
                parts.extend(
                    paragraph.text
                    for paragraph in container.paragraphs
                    if paragraph.text.strip()
                )
        return _bounded_result("\n".join(parts), [])
    except Exception as exc:
        return ExtractionResult("", [f"DOCX 解析失败：{exc}"])


def _extract_doc(data: bytes) -> ExtractionResult:
    try:
        with tempfile.NamedTemporaryFile(suffix=".doc") as source:
            source.write(data)
            source.flush()
            completed = subprocess.run(
                ["antiword", source.name],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
                timeout=60,
            )
    except FileNotFoundError:
        return ExtractionResult("", ["DOC 提取工具 antiword 不可用"])
    except (OSError, subprocess.SubprocessError) as exc:
        return ExtractionResult("", [f"DOC 解析失败：{exc}"])
    if completed.returncode:
        error = _decode_text(completed.stderr).strip() or f"antiword 退出码 {completed.returncode}"
        return ExtractionResult("", [f"DOC 解析失败：{error}"])
    return _bounded_result(_decode_text(completed.stdout), [])


def _safe_archive_name(value: str) -> str:
    normalized = str(value or "").replace("\\", "/")
    path = PurePosixPath(normalized)
    if not normalized or path.is_absolute() or ".." in path.parts:
        raise ValueError("压缩包包含不安全的文件路径")
    return normalized


def _archive_entry_result(name: str, result: ExtractionResult) -> str:
    body = result.text or f"[文本提取失败：{'；'.join(result.errors)}]"
    return f"压缩包内文件：{name}\n{body}"


def _extract_zip(data: bytes, depth: int) -> ExtractionResult:
    if depth >= MAX_ARCHIVE_DEPTH:
        return ExtractionResult("", [f"压缩包嵌套超过 {MAX_ARCHIVE_DEPTH} 层上限"])
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        entries = [item for item in archive.infolist() if not item.is_dir()]
        if len(entries) > MAX_ARCHIVE_FILES:
            return ExtractionResult("", [f"压缩包文件数超过 {MAX_ARCHIVE_FILES} 个上限"])
        if sum(item.file_size for item in entries) > MAX_ARCHIVE_EXPANDED_BYTES:
            return ExtractionResult("", ["压缩包展开后超过 80 MB 上限"])
        parts = []
        errors = []
        for item in entries:
            name = _safe_archive_name(item.filename)
            if stat.S_ISLNK(item.external_attr >> 16):
                errors.append(f"{name}：不允许压缩包符号链接")
                continue
            if item.flag_bits & 0x1:
                errors.append(f"{name}：文件已加密")
                continue
            with archive.open(item) as source:
                child_data = source.read(MAX_ATTACHMENT_BYTES + 1)
            if len(child_data) > MAX_ATTACHMENT_BYTES:
                errors.append(f"{name}：文件超过 30 MB 上限")
                continue
            child = extract_document_text(name, child_data, depth=depth + 1)
            parts.append(_archive_entry_result(name, child))
            errors.extend(f"{name}：{message}" for message in child.errors)
        return _bounded_result("\n\n".join(parts), errors)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        return ExtractionResult("", [f"ZIP 解析失败：{exc}"])


def _extract_rar(data: bytes, depth: int) -> ExtractionResult:
    if depth >= MAX_ARCHIVE_DEPTH:
        return ExtractionResult("", [f"压缩包嵌套超过 {MAX_ARCHIVE_DEPTH} 层上限"])
    try:
        with rarfile.RarFile(io.BytesIO(data)) as archive:
            entries = [item for item in archive.infolist() if not item.isdir()]
            if len(entries) > MAX_ARCHIVE_FILES:
                return ExtractionResult("", [f"压缩包文件数超过 {MAX_ARCHIVE_FILES} 个上限"])
            if sum(item.file_size for item in entries) > MAX_ARCHIVE_EXPANDED_BYTES:
                return ExtractionResult("", ["压缩包展开后超过 80 MB 上限"])
            parts = []
            errors = []
            for item in entries:
                name = _safe_archive_name(item.filename)
                if item.needs_password():
                    errors.append(f"{name}：文件已加密")
                    continue
                with archive.open(item) as source:
                    child_data = source.read(MAX_ATTACHMENT_BYTES + 1)
                if len(child_data) > MAX_ATTACHMENT_BYTES:
                    errors.append(f"{name}：文件超过 30 MB 上限")
                    continue
                child = extract_document_text(name, child_data, depth=depth + 1)
                parts.append(_archive_entry_result(name, child))
                errors.extend(f"{name}：{message}" for message in child.errors)
            return _bounded_result("\n\n".join(parts), errors)
    except Exception as exc:
        return ExtractionResult("", [f"RAR 解析失败：{exc}"])


def _looks_like_text(data: bytes) -> bool:
    sample = data[:4096]
    if not sample or b"\x00" in sample:
        return False
    printable = sum(byte in b"\n\r\t" or 32 <= byte < 127 or byte >= 0x80 for byte in sample)
    return printable / len(sample) >= 0.85


def extract_document_text(filename: str, data: bytes, *, depth: int = 0) -> ExtractionResult:
    suffix = os.path.splitext(str(filename or "").lower())[1]
    if data.startswith(b"%PDF-") or suffix == ".pdf":
        return _extract_pdf(data)
    if suffix == ".docx":
        return _extract_docx(data)
    if data.startswith(b"Rar!\x1a\x07") or suffix == ".rar":
        return _extract_rar(data, depth)
    if data.startswith(b"PK\x03\x04") or suffix in {".zip", ".zyzf"}:
        return _extract_zip(data, depth)
    if data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1") or suffix == ".doc":
        return _extract_doc(data)
    if suffix in TEXT_EXTENSIONS or _looks_like_text(data):
        return _bounded_result(_decode_text(data), [])
    return ExtractionResult("", [f"暂不支持该附件格式（{suffix or '无扩展名'}）"])


class AttachmentTextFetcher:
    def __init__(self, timeout: float = 30) -> None:
        self.timeout = max(5.0, float(timeout or 30))
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "Chrome/140.0.0.0 Safari/537.36"
            ),
            "Accept": "application/pdf,application/zip,application/octet-stream,*/*",
        })

    def fetch_all(self, detail: dict) -> AttachmentBatchResult:
        references = extract_attachment_references(detail)
        if not references:
            return AttachmentBatchResult("", True, 0, [])

        sections = []
        errors = []
        downloaded_total = 0
        for reference in references:
            try:
                remaining = MAX_TOTAL_ATTACHMENT_BYTES - downloaded_total
                if remaining <= 0:
                    raise ValueError("公告附件下载总量超过 80 MB 上限")
                data, _final_url, _content_type = download_public_bytes(
                    self.session,
                    reference.url,
                    timeout=self.timeout,
                    max_bytes=min(MAX_ATTACHMENT_BYTES, remaining),
                )
                downloaded_total += len(data)
                result = extract_document_text(reference.name, data)
            except Exception as exc:
                result = ExtractionResult("", [f"附件下载或解析失败：{exc}"])

            if result.errors:
                errors.extend(f"{reference.name}：{message}" for message in result.errors)
            body = result.text or f"[附件文本提取失败：{'；'.join(result.errors)}]"
            sections.append(f"附件正文：{reference.name}\n{body}")

        return AttachmentBatchResult(
            "\n\n".join(sections),
            not errors,
            len(references),
            errors,
        )


def append_attachment_text(
    content: str,
    detail: dict,
    fetcher: AttachmentTextFetcher,
) -> tuple[str, bool, int, list[str]]:
    result = fetcher.fetch_all(detail)
    parts = [str(content or "").strip(), result.text.strip()]
    merged = "\n\n".join(part for part in parts if part)
    return merged, result.complete, result.count, result.errors
