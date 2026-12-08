from html import escape
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit


MAX_PASTED_IMAGE_FILE_SIZE = 8 * 1024 * 1024
MAX_INLINE_IMAGE_DATA_URL_LENGTH = ((MAX_PASTED_IMAGE_FILE_SIZE + 2) // 3) * 4 + 32
MAX_RICH_TEXT_HTML_LENGTH = 40 * 1024 * 1024
BLOCK_TAGS = frozenset({"blockquote", "div", "h2", "h3", "li", "ol", "p", "pre", "ul"})


def _safe_link_url(value: str) -> str:
    href = str(value or "").strip()
    if not href or len(href) > 2048 or any(ord(char) < 32 for char in href):
        return ""
    if re.sub(r"\s+", "", href[:32]).lower().startswith(("javascript:", "vbscript:", "data:")):
        return ""
    try:
        parsed = urlsplit(href)
    except ValueError:
        return ""
    if parsed.scheme and parsed.scheme.lower() not in {"http", "https", "mailto", "tel"}:
        return ""
    if not parsed.scheme and href.startswith(("//", "\\")):
        return ""
    return href


def _safe_image_source(value: str) -> str:
    source = str(value or "").strip()
    if len(source) > MAX_INLINE_IMAGE_DATA_URL_LENGTH:
        return ""
    pattern = r"data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+"
    return source if re.fullmatch(pattern, source, re.IGNORECASE) else ""


class RichTextSanitizer(HTMLParser):
    BLOCKED_CONTENT_TAGS = {"iframe", "math", "object", "script", "style", "svg"}
    IGNORED_VOID_TAGS = {"embed", "link", "meta"}
    ALLOWED_TAGS = {
        "a", "b", "blockquote", "br", "code", "div", "em", "h2", "h3",
        "i", "img", "li", "ol", "p", "pre", "s", "strong", "u", "ul",
    }
    VOID_TAGS = {"br", "img"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.open_tags: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        normalized = str(tag or "").lower()
        if normalized in self.IGNORED_VOID_TAGS:
            return
        if normalized in self.BLOCKED_CONTENT_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth or normalized not in self.ALLOWED_TAGS:
            return
        attributes = {str(name or "").lower(): str(value or "") for name, value in attrs}
        attr_text = ""
        if normalized == "a":
            href = _safe_link_url(attributes.get("href", ""))
            if href:
                safe_attrs = [f'href="{escape(href, quote=True)}"']
                if attributes.get("target") == "_blank":
                    safe_attrs.extend(['target="_blank"', 'rel="noopener noreferrer"'])
                attr_text = f" {' '.join(safe_attrs)}"
        elif normalized == "img":
            source = _safe_image_source(attributes.get("src", ""))
            if not source:
                return
            attr_text = f' src="{escape(source, quote=True)}" alt="" loading="lazy"'
        self.parts.append(f"<{normalized}{attr_text}>")
        if normalized not in self.VOID_TAGS:
            self.open_tags.append(normalized)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if str(tag or "").lower() not in self.VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        normalized = str(tag or "").lower()
        if normalized in self.IGNORED_VOID_TAGS:
            return
        if normalized in self.BLOCKED_CONTENT_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth or normalized not in self.ALLOWED_TAGS or normalized in self.VOID_TAGS:
            return
        if normalized not in self.open_tags:
            return
        while self.open_tags:
            current = self.open_tags.pop()
            self.parts.append(f"</{current}>")
            if current == normalized:
                break

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(escape(str(data or ""), quote=False))

    def html(self) -> str:
        while self.open_tags:
            self.parts.append(f"</{self.open_tags.pop()}>")
        return "".join(self.parts).strip()


class PlainTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag, _attrs):
        normalized = str(tag or "").lower()
        if normalized == "img":
            self.parts.append("\n[图片]\n")
        elif normalized in BLOCK_TAGS or normalized == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if str(tag or "").lower() in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(str(data or ""))

    def text(self) -> str:
        lines = [" ".join(line.split()) for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line).strip()


def sanitize_rich_text(value: str, *, field_label: str, allow_empty: bool = False) -> tuple[str, str]:
    raw_html = str(value or "")
    if len(raw_html) > MAX_RICH_TEXT_HTML_LENGTH:
        raise ValueError(f"{field_label}内容过长")
    try:
        sanitizer = RichTextSanitizer()
        sanitizer.feed(raw_html)
        sanitizer.close()
        safe_html = sanitizer.html()
        extractor = PlainTextExtractor()
        extractor.feed(safe_html)
        extractor.close()
        plain_text = extractor.text()
    except Exception as exc:
        raise ValueError(f"{field_label}内容格式无效") from exc
    if not plain_text and not allow_empty:
        raise ValueError(f"{field_label}不能为空")
    return safe_html, plain_text
