from __future__ import annotations

import base64
import ipaddress
import json
import os
import re
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlparse

import requests
import trafilatura

from procurement_intelligence_api.lecai import clean_value, has_unresolved_private_chars


MIN_COMPLETE_CONTENT_CHARS = 500
MAX_SOURCE_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 5
ALLOWED_CONTENT_TYPES = ("text/html", "text/plain", "application/xhtml+xml")
ATTACHMENT_EXTENSIONS = {
    ".csv", ".doc", ".docx", ".pdf", ".rar", ".rtf", ".txt", ".xls",
    ".xlsx", ".zip", ".zyzf",
}
SOURCE_URL_REPAIRS = (
    ("¬ice", "&notice"),
    ("&amp;", "&"),
)
CODE_CONTENT_MARKERS = (
    "document.createelement(",
    "document.write(",
    "location.href",
    "console.log(",
    "window.onload",
    "scriptele",
)


class PublicSourceError(RuntimeError):
    pass


@dataclass(frozen=True)
class SourceAttachment:
    name: str
    url: str


@dataclass(frozen=True)
class PublicSourceResult:
    content: str
    attachments: tuple[SourceAttachment, ...] = ()


class _SourceAttachmentParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[tuple[str, str, str]] = []
        self._href = ""
        self._onclick = ""
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() != "a":
            return
        values = {str(key).lower(): str(value or "") for key, value in attrs}
        self._href = values.get("href", "").strip()
        self._onclick = values.get("onclick", "").strip()
        self._parts = []

    def handle_data(self, data: str) -> None:
        if self._href or self._onclick:
            self._parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "a" or not (self._href or self._onclick):
            return
        self.anchors.append((self._href, self._onclick, "".join(self._parts).strip()))
        self._href = ""
        self._onclick = ""
        self._parts = []


def repair_source_url(value: str) -> str:
    normalized = str(value or "").strip()
    for broken, replacement in SOURCE_URL_REPAIRS:
        normalized = normalized.replace(broken, replacement)
    return normalized


def extract_source_urls(*values) -> list[str]:
    candidates = []

    def collect(value) -> None:
        if isinstance(value, dict):
            for key in ("url", "sourceUrl", "announcementUrl"):
                collect(value.get(key))
            return
        if isinstance(value, (list, tuple, set)):
            for item in value:
                collect(item)
            return
        if not isinstance(value, str):
            return
        normalized = value.strip()
        if not normalized:
            return
        if normalized[:1] in {"[", "{"}:
            try:
                collect(json.loads(normalized))
                return
            except (TypeError, ValueError):
                pass
        candidates.extend(re.split(r",(?=https?://)", normalized))

    for value in values:
        collect(value)

    result = []
    seen = set()
    for candidate in candidates:
        normalized = repair_source_url(candidate)
        if not normalized.startswith(("http://", "https://")) or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def validate_public_url(value: str) -> str:
    normalized = repair_source_url(value)
    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise PublicSourceError("source URL must use HTTP or HTTPS")
    if parsed.username or parsed.password:
        raise PublicSourceError("source URL must not contain credentials")

    try:
        addresses = {
            item[4][0]
            for item in socket.getaddrinfo(
                parsed.hostname,
                parsed.port or (443 if parsed.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        }
    except OSError as exc:
        raise PublicSourceError(f"source hostname cannot be resolved: {exc}") from exc
    if not addresses:
        raise PublicSourceError("source hostname has no address")
    for address in addresses:
        try:
            if not ipaddress.ip_address(address).is_global:
                raise PublicSourceError("source URL resolves to a non-public address")
        except ValueError as exc:
            raise PublicSourceError("source hostname returned an invalid address") from exc
    return normalized


def download_public_bytes(
    session: requests.Session,
    source_url: str,
    *,
    timeout: float,
    max_bytes: int,
    allowed_content_types: tuple[str, ...] | None = None,
) -> tuple[bytes, str, str]:
    current_url = validate_public_url(source_url)
    for _redirect in range(MAX_REDIRECTS + 1):
        response = session.get(
            current_url,
            timeout=timeout,
            allow_redirects=False,
            stream=True,
        )
        try:
            if response.is_redirect or response.is_permanent_redirect:
                location = response.headers.get("location", "").strip()
                if not location:
                    raise PublicSourceError("source redirect has no location")
                current_url = validate_public_url(urljoin(current_url, location))
                continue
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if allowed_content_types and content_type and not any(
                value in content_type for value in allowed_content_types
            ):
                raise PublicSourceError(f"unsupported source content type: {content_type}")
            try:
                content_length = int(response.headers.get("content-length", "0"))
            except ValueError:
                content_length = 0
            if content_length > max_bytes:
                raise PublicSourceError(f"source resource is larger than {max_bytes} bytes")
            chunks = []
            total = 0
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise PublicSourceError(f"source resource is larger than {max_bytes} bytes")
                chunks.append(chunk)
            return b"".join(chunks), current_url, content_type
        finally:
            response.close()
    raise PublicSourceError("source URL redirected too many times")


def extract_source_text(document: bytes | str, url: str = "") -> str:
    try:
        extracted = trafilatura.extract(
            document,
            url=url or None,
            output_format="txt",
            include_comments=False,
            include_tables=True,
            favor_recall=True,
            deduplicate=True,
        )
    except Exception as exc:
        raise PublicSourceError(f"source content extraction failed: {exc}") from exc
    value = clean_value(extracted or "")
    return value if isinstance(value, str) else ""


def extract_source_attachments(document: bytes | str, url: str = "") -> tuple[SourceAttachment, ...]:
    if isinstance(document, bytes):
        document = document.decode("utf-8", errors="replace")
    parser = _SourceAttachmentParser()
    try:
        parser.feed(str(document or ""))
        parser.close()
    except Exception:
        return ()

    result = []
    seen = set()
    for href, _onclick, label in parser.anchors:
        if not href or href.lower().startswith(("javascript:", "data:", "blob:")):
            continue
        absolute_url = repair_source_url(urljoin(url, href))
        suffix = os.path.splitext(urlparse(absolute_url).path.lower())[1]
        if suffix not in ATTACHMENT_EXTENSIONS or absolute_url in seen:
            continue
        seen.add(absolute_url)
        name = str(clean_value(label) or "").strip()
        if not name:
            name = os.path.basename(urlparse(absolute_url).path) or f"附件{len(result) + 1}"
        result.append(SourceAttachment(name=name, url=absolute_url))
    return tuple(result)


def is_complete_source_content(candidate: str) -> bool:
    normalized = str(candidate or "").strip()
    if has_unresolved_private_chars(normalized) or is_code_like_source_content(normalized):
        return False
    return len(normalized) >= MIN_COMPLETE_CONTENT_CHARS


def is_code_like_source_content(candidate: str) -> bool:
    normalized = str(candidate or "").lower()
    return sum(marker in normalized for marker in CODE_CONTENT_MARKERS) >= 2


class PublicSourceFetcher:
    def __init__(self, timeout: float = 30) -> None:
        self.timeout = max(5.0, float(timeout or 30))
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "Chrome/140.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
        })

    def _download(self, source_url: str) -> tuple[bytes, str]:
        document, final_url, _content_type = download_public_bytes(
            self.session,
            source_url,
            timeout=self.timeout,
            max_bytes=MAX_SOURCE_BYTES,
            allowed_content_types=ALLOWED_CONTENT_TYPES,
        )
        return document, final_url

    @staticmethod
    def _is_liaoning_source(source_url: str) -> bool:
        hostname = (urlparse(source_url).hostname or "").lower()
        return hostname == "ccgp-liaoning.gov.cn" or hostname.endswith(".ccgp-liaoning.gov.cn")

    @staticmethod
    def _is_xizang_source(source_url: str) -> bool:
        hostname = (urlparse(source_url).hostname or "").lower()
        return hostname == "ggzy.xizang.gov.cn"

    def _post_public_json(self, url: str, payload: dict) -> dict:
        normalized_url = validate_public_url(url)
        response = self.session.post(
            normalized_url,
            json=payload,
            timeout=self.timeout,
            allow_redirects=False,
        )
        try:
            if response.is_redirect or response.is_permanent_redirect:
                raise PublicSourceError("source API unexpectedly redirected")
            response.raise_for_status()
            data = response.json()
        except PublicSourceError:
            raise
        except Exception as exc:
            raise PublicSourceError(f"source API request failed: {exc}") from exc
        finally:
            response.close()
        if not isinstance(data, dict):
            raise PublicSourceError("source API returned invalid JSON")
        return data

    def _resolve_liaoning_attachments(
        self,
        document: str,
        source_url: str,
    ) -> tuple[SourceAttachment, ...]:
        parser = _SourceAttachmentParser()
        parser.feed(document)
        parser.close()
        parsed_source = urlparse(source_url)
        endpoint = (
            f"{parsed_source.scheme}://{parsed_source.netloc}"
            "/gateway/complaint_core/homePage/getFilePath"
        )
        result = list(extract_source_attachments(document, source_url))
        seen = {item.url for item in result}
        for _href, onclick, label in parser.anchors:
            match = re.search(r"downloadFile\(\s*(['\"])(.*?)\1\s*\)", onclick)
            if not match:
                continue
            query = parse_qs(urlparse(match.group(2)).query)
            file_name = str((query.get("fileName") or [""])[0]).strip()
            origin_name = str((query.get("orginFileName") or [label or "附件"])[0]).strip()
            if not file_name:
                continue
            payload = {
                "fileName": base64.b64encode(file_name.encode("utf-8")).decode("ascii"),
                "originFileName": base64.b64encode(origin_name.encode("utf-8")).decode("ascii"),
            }
            response = self._post_public_json(endpoint, payload)
            attachment_url = validate_public_url(str(response.get("data") or ""))
            if attachment_url in seen:
                continue
            seen.add(attachment_url)
            result.append(SourceAttachment(name=origin_name or label or "附件", url=attachment_url))
        return tuple(result)

    def _fetch_liaoning(
        self,
        source_url: str,
        title: str,
    ) -> PublicSourceResult:
        parsed = urlparse(validate_public_url(source_url))
        info_type = str((parse_qs(parsed.query).get("infoTypeCode") or [""])[0]).strip()
        if not title or not info_type:
            raise PublicSourceError("Liaoning source lookup requires title and information type")
        endpoint = f"{parsed.scheme}://{parsed.netloc}/gateway/esservice/homePage/getHomePunInfoList"
        payload = {
            "title": title,
            "infoTypeCode": json.dumps([info_type], ensure_ascii=True, separators=(",", ":")),
            "current": 1,
            "rowCount": 100,
        }
        response = self._post_public_json(endpoint, payload)
        rows = ((response.get("data") or {}).get("data") or [])
        normalized_title = str(clean_value(title) or "").strip()
        matches = [
            row for row in rows
            if isinstance(row, dict)
            and str(clean_value(row.get("title")) or "").strip() == normalized_title
            and str(row.get("infoTypeCode") or "").strip() == info_type
        ]
        if not matches:
            raise PublicSourceError("Liaoning source title lookup returned no exact match")
        row = max(matches, key=lambda item: str(item.get("releaseDate") or ""))
        document = str(row.get("contentExt") or row.get("content") or "")
        content = extract_source_text(document, source_url)
        if not is_complete_source_content(content):
            content = str(clean_value(document) or "").strip()
        if not is_complete_source_content(content):
            raise PublicSourceError("Liaoning source API did not contain a complete announcement body")
        attachments = self._resolve_liaoning_attachments(document, source_url)
        return PublicSourceResult(content=content, attachments=attachments)

    def _fetch_xizang(
        self,
        source_url: str,
        title: str,
        page_document: bytes | str,
    ) -> PublicSourceResult:
        if isinstance(page_document, bytes):
            page_document = page_document.decode("utf-8", errors="replace")
        project_match = re.search(r"\bvar\s+pc\s*=\s*(['\"])(.*?)\1", page_document)
        path = urlparse(source_url).path.strip("/").split("/", 1)[0]
        if not project_match or not project_match.group(2).strip() or not path:
            raise PublicSourceError("Xizang source page did not expose project lookup parameters")

        parsed = urlparse(validate_public_url(source_url))
        endpoint = f"{parsed.scheme}://{parsed.netloc}/personalitySearch/initDetailbyProjectCode"
        response = self._post_public_json(endpoint, {
            "projectCode": project_match.group(2).strip(),
            "path": path,
            "sId": 22,
        })
        rows = ((response.get("data") or {}).get("listData") or [])
        normalized_title = str(clean_value(title) or "").strip()
        matches = [
            row for row in rows
            if isinstance(row, dict)
            and (
                not normalized_title
                or str(clean_value(row.get("title")) or "").strip() == normalized_title
            )
        ]
        if not matches:
            raise PublicSourceError("Xizang source project lookup returned no exact match")
        row = max(matches, key=lambda item: str(item.get("publishTime") or ""))
        document = str(row.get("txt") or "")
        content = str(clean_value(document) or "").strip()
        content = "\n".join(line for line in content.splitlines() if line.strip() != "XXXXX")
        if not is_complete_source_content(content):
            raise PublicSourceError("Xizang source API did not contain a complete announcement body")
        return PublicSourceResult(
            content=content,
            attachments=extract_source_attachments(document, source_url),
        )

    def fetch_result(
        self,
        source_url: str,
        *,
        title: str = "",
    ) -> PublicSourceResult:
        if self._is_liaoning_source(source_url) and title:
            try:
                return self._fetch_liaoning(source_url, title)
            except PublicSourceError:
                pass
        document, final_url = self._download(source_url)
        if self._is_xizang_source(final_url):
            try:
                return self._fetch_xizang(final_url, title, document)
            except PublicSourceError:
                pass
        content = extract_source_text(document, final_url)
        if not is_complete_source_content(content):
            raise PublicSourceError("source page did not contain a complete announcement body")
        return PublicSourceResult(
            content=content,
            attachments=extract_source_attachments(document, final_url),
        )

    def fetch(self, source_url: str, *, title: str = "") -> str:
        return self.fetch_result(source_url, title=title).content


class PublicSourceBrowser:
    def __init__(self, timeout: float = 30, *, shared_browser=None) -> None:
        self.timeout = max(5.0, float(timeout or 30))
        self.playwright = None
        self.browser = shared_browser
        self._owns_browser = shared_browser is None
        self.context = None
        self.page = None
        self._allowed_origins: set[tuple[str, str, int | None]] = set()

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        if self.browser is None:
            self.playwright = sync_playwright().start()
            executable_path = os.getenv("LECAI_CHROMIUM_BINARY", "").strip() or None
            self.browser = self.playwright.chromium.launch(
                headless=True,
                executable_path=executable_path,
                args=[
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--ignore-certificate-errors",
                ],
            )
        self.context = self.browser.new_context(
            ignore_https_errors=True,
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "Chrome/140.0.0.0 Safari/537.36"
            ),
        )
        self.page = self.context.new_page()
        self.page.route("**/*", self._route_public_requests)
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        if self.context is not None:
            self.context.close()
            self.context = None
        if self.browser is not None and self._owns_browser:
            self.browser.close()
            self.browser = None
        self.page = None
        if self.playwright is not None:
            self.playwright.stop()
            self.playwright = None

    def _route_public_requests(self, route, request) -> None:
        parsed = urlparse(request.url)
        if parsed.scheme in {"about", "blob", "data"}:
            route.continue_()
            return
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            route.abort()
            return
        origin = (parsed.scheme, parsed.hostname.lower(), parsed.port)
        if origin not in self._allowed_origins:
            try:
                validate_public_url(request.url)
            except PublicSourceError:
                route.abort()
                return
            self._allowed_origins.add(origin)
        route.continue_()

    def fetch_result(self, source_url: str) -> PublicSourceResult:
        if self.page is None:
            raise PublicSourceError("source browser is not running")
        normalized_url = validate_public_url(source_url)
        try:
            response = self.page.goto(
                normalized_url,
                wait_until="domcontentloaded",
                timeout=self.timeout * 1000,
            )
            if response is not None and response.status >= 400:
                raise PublicSourceError(f"source browser returned HTTP {response.status}")
            try:
                self.page.wait_for_load_state("networkidle", timeout=min(self.timeout, 10) * 1000)
            except Exception:
                pass
            self.page.wait_for_timeout(1000)
            candidates = []
            for frame in self.page.frames:
                try:
                    final_url = validate_public_url(frame.url)
                    document = frame.content()
                    content = extract_source_text(document, final_url)
                    if not is_complete_source_content(content):
                        content = str(clean_value(
                            frame.locator("body").inner_text(timeout=self.timeout * 1000)
                        ) or "").strip()
                    if is_complete_source_content(content):
                        candidates.append(PublicSourceResult(
                            content=content,
                            attachments=extract_source_attachments(document, final_url),
                        ))
                except Exception:
                    continue
        except PublicSourceError:
            raise
        except Exception as exc:
            raise PublicSourceError(f"source browser failed: {exc}") from exc
        if not candidates:
            raise PublicSourceError("source browser did not contain a complete announcement body")
        return max(candidates, key=lambda item: len(item.content))

    def fetch(self, source_url: str) -> str:
        return self.fetch_result(source_url).content
