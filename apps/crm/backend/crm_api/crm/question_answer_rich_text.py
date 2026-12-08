"""Safe HTML matching the shared proposal editor; plain text remains searchable."""

import re
from html import escape
from html.parser import HTMLParser


MAX_REPLY_HTML_LENGTH = 40 * 1024 * 1024
MAX_REPLY_PAYLOAD_SIZE = 44 * 1024 * 1024
MAX_IMAGE_SOURCE_LENGTH = ((8 * 1024 * 1024 + 2) // 3) * 4 + 32
BLOCK_TAGS = {"blockquote", "div", "h2", "h3", "li", "ol", "p", "pre", "ul"}


class _ReplyHtmlSanitizer(HTMLParser):
    ALLOWED_TAGS = {
        "a", "b", "blockquote", "br", "code", "div", "em", "h2", "h3",
        "i", "img", "li", "ol", "p", "pre", "span", "strong", "u", "ul",
    }
    BLOCKED_TAGS = {"iframe", "math", "object", "script", "style", "svg"}
    IGNORED_VOID_TAGS = {"embed", "link", "meta"}
    VOID_TAGS = {"br", "img"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.open_tags = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORED_VOID_TAGS:
            return
        if tag in self.BLOCKED_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth or tag not in self.ALLOWED_TAGS:
            return
        attributes = dict(attrs)
        attr_text = ""
        if tag == "a":
            href = (attributes.get("href") or "").strip()
            if (len(href) <= 2048 and re.match(r"^(https?:|mailto:|tel:|/(?!/)|#)", href, re.I)
                    and not any(ord(char) < 32 for char in href)):
                attr_text = f' href="{escape(href, quote=True)}" target="_blank" rel="noopener noreferrer"'
        elif tag == "img":
            source = (attributes.get("src") or "").strip()
            if len(source) > MAX_IMAGE_SOURCE_LENGTH or not re.fullmatch(
                r"data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+", source, re.I,
            ):
                return
            attr_text = f' src="{escape(source, quote=True)}" alt="" loading="lazy"'
        self.parts.append(f"<{tag}{attr_text}>")
        if tag not in self.VOID_TAGS:
            self.open_tags.append(tag)

    def handle_endtag(self, tag):
        if tag in self.IGNORED_VOID_TAGS:
            return
        if tag in self.BLOCKED_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth or tag not in self.open_tags:
            return
        while self.open_tags:
            current = self.open_tags.pop()
            self.parts.append(f"</{current}>")
            if current == tag:
                break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID_TAGS:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(escape(data, quote=False))

    def html(self):
        while self.open_tags:
            self.parts.append(f"</{self.open_tags.pop()}>")
        return "".join(self.parts).strip()


class _ReplyTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            self.parts.append("\n[图片]\n")
        elif tag in BLOCK_TAGS or tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        lines = [" ".join(line.split()) for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line).strip()


def sanitize_reply_html(value):
    if not isinstance(value, str):
        raise ValueError("请填写解答内容")
    if len(value) > MAX_REPLY_HTML_LENGTH:
        raise ValueError("解答内容过长")
    sanitizer = _ReplyHtmlSanitizer()
    sanitizer.feed(value)
    sanitizer.close()
    html = sanitizer.html()
    extractor = _ReplyTextExtractor()
    extractor.feed(html)
    extractor.close()
    text = extractor.text()
    if not text:
        raise ValueError("请填写解答内容")
    if len(text) > 10_000:
        raise ValueError("解答内容最多10000字")
    return html, text
