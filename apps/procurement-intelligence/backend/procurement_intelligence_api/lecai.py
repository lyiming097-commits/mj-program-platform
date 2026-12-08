from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote

import requests


BASE_URL = "https://bx.lecaiyun.com"
SUBSCRIPTION_PAGE = "/bx-index/work-bench/subscription-list"
LOGIN_API = "/api/biz-data/superBid/user/login/zcy"
USER_API = "/api/biz-data/superBid/user/basic"
SUBSCRIPTIONS_API = "/api/biz-data/superBid/workbench/p1/subscriptions/v2"
SUBSCRIPTION_DETAIL_API = "/api/biz-data/superBid/workbench/p1/subscription/{subscription_id}"
SUBSCRIPTION_ITEMS_API = "/api/biz-data/superBid/workbench/p1/subscription/v2/page"
ANNOUNCEMENT_DETAIL_API = "/api/biz-data/superBid/announcement/getDetail"
ANNOUNCEMENT_DETAIL_PAGE = "/bx-index/pure/announcement-detail/{announcement_id}/{bid_source}"

PRIVATE_CHAR_RE = re.compile(r"[\ue000-\uf8ff]")
FONT_MAP_PATH = Path(__file__).with_name("lecai_font_map.json")
# These glyphs are visually close in PingFang, but the initial outline match
# selected a different CJK character. Each correction was verified in context.
FONT_MAP_CORRECTIONS = {
    0xF005: "据",
    0xF067: "术",
    0xF0A3: "院",
    0xF105: "全",
    0xF110: "支",
    0xF1AC: "统",
    0xF261: "任",
    0xF2D7: "情",
    0xF2E6: "赣",
    0xF34B: "机",
    0xF34C: "必",
    0xF34F: "依",
    0xF3D5: "责",
    0xF40E: "照",
    0xF4D9: "辆",
    0xF517: "由",
    0xF51F: "明",
    0xF5B4: "法",
    0xF642: "市",
    0xF67D: "太",
    0xF6B4: "大",
    0xF6F3: "未",
    0xF7D0: "资",
    0xF801: "评",
    0xF811: "坏",
    0xF88A: "构",
    0xF88B: "护",
}
BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "br", "caption", "dd", "div",
    "dl", "dt", "figcaption", "figure", "footer", "h1", "h2", "h3", "h4",
    "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre",
    "section", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul",
}
SKIPPED_TAGS = {"script", "style"}


def _load_font_map() -> dict[int, str]:
    try:
        payload = json.loads(FONT_MAP_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        payload = {}
    result = {
        int(codepoint): str(value)
        for codepoint, value in payload.items()
        if str(codepoint).isdigit() and isinstance(value, str) and value
    }
    result.update(FONT_MAP_CORRECTIONS)
    return result


LECAI_FONT_MAP = _load_font_map()


class LecaiError(RuntimeError):
    pass


class LecaiChallengeRequired(LecaiError):
    pass


AUTH_EXPIRED_MARKERS = (
    "未登录",
    "登录已失效",
    "登录失效",
    "会话已过期",
    "请先登录",
    "请重新登录",
)


def is_auth_expired_error(error: Exception) -> bool:
    message = str(error or "")
    return any(marker in message for marker in AUTH_EXPIRED_MARKERS)


@dataclass
class Credentials:
    username: str
    password: str


class _PlainTextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipped_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        normalized = tag.lower()
        if normalized in SKIPPED_TAGS:
            self.skipped_depth += 1
        elif not self.skipped_depth and normalized in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        normalized = tag.lower()
        if normalized in SKIPPED_TAGS:
            self.skipped_depth = max(0, self.skipped_depth - 1)
        elif not self.skipped_depth and normalized in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skipped_depth:
            self.parts.append(data)


def read_credentials(path: Path | None) -> Credentials:
    username = os.getenv("LECAI_USERNAME")
    password = os.getenv("LECAI_PASSWORD")
    if username and password:
        return Credentials(username=username.strip(), password=password.strip())
    if not path or not path.exists():
        raise FileNotFoundError("未配置招采情报 App 的乐采账号 Secret")
    lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    if len(lines) < 2:
        raise ValueError("乐采账号 Secret 必须分别包含用户名和密码两行")
    return Credentials(username=lines[0], password=lines[1])


def normalize_text(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value
    if "<" in text and ">" in text:
        parser = _PlainTextHTMLParser()
        try:
            parser.feed(text)
            parser.close()
            text = "".join(parser.parts)
        except Exception:
            text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text).replace("\xa0", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line).strip()


def decode_private_chars(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    return "".join(
        LECAI_FONT_MAP.get(ord(character), character)
        if "\ue000" <= character <= "\uf8ff"
        else character
        for character in value
    )


def has_unresolved_private_chars(value: Any) -> bool:
    return isinstance(value, str) and bool(PRIVATE_CHAR_RE.search(value))


def clean_value(value: Any) -> Any:
    value = normalize_text(decode_private_chars(value))
    if isinstance(value, str):
        value = value.strip()
    return value


def first_clean(*values: Any) -> str:
    for value in values:
        normalized = clean_value(value)
        if isinstance(normalized, str) and normalized:
            return normalized
    return ""


def longest_clean(*values: Any) -> str:
    candidates = [
        normalized
        for value in values
        if isinstance((normalized := clean_value(value)), str) and normalized
    ]
    return max(candidates, key=len, default="")


def extract_raw_content(item: dict[str, Any]) -> str:
    candidates = [
        value.strip()
        for key in ("wxContent", "content", "annContentHighLight", "contentHighlightSummary")
        if isinstance((value := item.get(key)), str) and value.strip()
    ]
    return max(candidates, key=len, default="")


def extract_first(text: str, patterns: Iterable[str]) -> str:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.S)
        if not match:
            continue
        value = normalize_text(match.group(1))
        value = re.split(
            r"\s+(?:地址|地 址|联系方式|联系人|项目联系人|电话|电 话|供应商|采购人|采购代理机构|名称|名 称)[:：]",
            value,
            maxsplit=1,
        )[0]
        value = re.sub(r"\s{2,}.*$", "", value).strip(" ，,。；;：:")
        if value and not PRIVATE_CHAR_RE.search(value):
            return value
    return ""


def extract_clean_fields(item: dict[str, Any]) -> dict[str, str]:
    content = longest_clean(
        item.get("wxContent"),
        item.get("content"),
        item.get("annContentHighLight"),
        item.get("contentHighlightSummary"),
    )
    title = first_clean(item.get("announcementTitle"), item.get("annTitleHighLight"))
    purchaser_name = first_clean(item.get("purchaserOrgNameKey"), item.get("purchaserOrgName"))
    if not purchaser_name and content:
        purchaser_name = extract_first(content, [
            r"采购人（甲方）[:：]\s*(.+?)(?:\s+地\s*址[:：]|\s+联系方式[:：]|$)",
            r"采购人信息\s*名\s*称[:：]\s*(.+?)(?:\s+地\s*址[:：]|\s+联系方式[:：]|$)",
            r"采购单位[:：]\s*(.+?)(?:\s+地\s*址[:：]|\s+联系方式[:：]|$)",
            r"采购人[:：]\s*(.+?)(?:\s+地\s*址[:：]|\s+联系方式[:：]|$)",
        ])
    supplier_name = first_clean(item.get("bidSupplierOrgName"))
    if not supplier_name and content:
        supplier_name = extract_first(content, [
            r"供应商（乙方）[:：]\s*(.+?)(?:\s+地\s*址[:：]|\s+联系方式[:：]|$)",
            r"中标（成交）供应商名称[:：]\s*(.+?)(?:\s+中标|$)",
            r"供应商名称[:：]\s*(.+?)(?:\s+地址[:：]|\s+地\s*址[:：]|\s+联系方式[:：]|$)",
        ])
    return {
        "announcementTitle": title,
        "projectCode": first_clean(item.get("projectCode")) or extract_first(
            content,
            [r"项目编号[:：]\s*([^\s，,。；;]+)", r"合同编号[:：]\s*([^\s，,。；;]+)"],
        ),
        "projectName": first_clean(item.get("projectName")) or extract_first(content, [
            r"项目名称[:：]\s*(.+?)(?=\s+(?:[一二三四五六七八九十]+[、.．]|预算金额|最高限价|采购需求|本项目|合同履约|采购人|获取招标)|$)",
            r"合同名称[:：]\s*(.+?)(?=\s+(?:[一二三四五六七八九十]+[、.．]|项目编号|合同主体)|$)",
        ]),
        "purchaserOrgName": purchaser_name,
        "bidSupplierOrgName": supplier_name,
        "content": content,
        "annTitleHighLight": title,
        "annContentHighLight": content,
        "cityFlagName": first_clean(item.get("cityFlagName"), item.get("districtCityName")),
        "provinceFlagName": first_clean(item.get("provinceFlagName"), item.get("districtProvinceName")),
    }


def to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def api_data(payload: dict[str, Any], path: str) -> Any:
    if not payload.get("success"):
        message = payload.get("message") or payload.get("msg") or payload.get("error") or "请求失败"
        raise LecaiError(f"{path}: {message}")
    return payload.get("data")


class LecaiClient:
    def __init__(self, base_url: str = BASE_URL, timeout: float = 30, trust_env: bool = False) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.trust_env = trust_env
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
            "Origin": self.base_url,
            "Referer": f"{self.base_url}{SUBSCRIPTION_PAGE}",
        })

    def request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        response = self.session.request(method, f"{self.base_url}{path}", timeout=self.timeout, **kwargs)
        response.raise_for_status()
        try:
            return response.json()
        except ValueError as exc:
            raise LecaiError(f"{path}: 返回内容不是 JSON") from exc

    def login(self, credentials: Credentials) -> None:
        warmup = self.session.get(f"{self.base_url}{SUBSCRIPTION_PAGE}", timeout=self.timeout)
        if warmup.status_code != 404:
            warmup.raise_for_status()
        api_data(self.request("POST", LOGIN_API, json={
            "name": credentials.username,
            "password": credentials.password,
            "inviteCode": None,
            "inviteEnv": None,
            "channelCode": None,
            "ocpcString": None,
        }), LOGIN_API)
        api_data(self.request("GET", USER_API), USER_API)

    def subscriptions(self) -> list[dict[str, Any]]:
        return api_data(self.request("GET", SUBSCRIPTIONS_API), SUBSCRIPTIONS_API) or []

    def subscription_detail(self, subscription_id: str) -> dict[str, Any]:
        path = SUBSCRIPTION_DETAIL_API.format(subscription_id=subscription_id)
        return api_data(self.request("GET", path), path) or {}

    def subscription_items(self, payload: dict[str, Any]) -> dict[str, Any]:
        return api_data(self.request("POST", SUBSCRIPTION_ITEMS_API, json=payload), SUBSCRIPTION_ITEMS_API) or {}


class LecaiDetailBrowser:
    """Fetch full announcement bodies through the same browser flow used by Lecai."""

    def __init__(
        self,
        credentials: Credentials,
        base_url: str = BASE_URL,
        timeout: float = 30,
    ) -> None:
        self.credentials = credentials
        self.base_url = base_url.rstrip("/")
        self.timeout = max(5.0, float(timeout or 30))
        self.playwright = None
        self.browser = None
        self.page = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        self.playwright = sync_playwright().start()
        try:
            chromium_binary = os.getenv("LECAI_CHROMIUM_BINARY", "").strip() or None
            self.browser = self.playwright.chromium.launch(
                executable_path=chromium_binary,
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            self._new_page()
            self._login()
            return self
        except Exception as exc:
            self.__exit__(type(exc), exc, exc.__traceback__)
            if isinstance(exc, LecaiError):
                raise
            raise LecaiError(f"乐采网页登录失败：{exc}") from exc

    def _new_page(self) -> None:
        if self.browser is None:
            raise LecaiError("乐采详情浏览器尚未启动")
        if self.page is not None:
            self.page.close()
        self.page = self.browser.new_page(
            viewport={"width": 1440, "height": 1000},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
        )

    def _login(self) -> None:
        if self.page is None:
            raise LecaiError("乐采详情浏览器尚未启动")
        self.page.goto(
            f"{self.base_url}{SUBSCRIPTION_PAGE}",
            wait_until="domcontentloaded",
            timeout=self.timeout * 1000,
        )
        self.page.get_by_text("登录", exact=True).first.click(timeout=self.timeout * 1000)
        self.page.get_by_text("政采云登录", exact=True).click(timeout=self.timeout * 1000)
        self.page.get_by_placeholder("请输入用户名").fill(self.credentials.username)
        self.page.get_by_placeholder("请输入密码").fill(self.credentials.password)
        with self.page.expect_response(
            lambda response: LOGIN_API in response.url,
            timeout=self.timeout * 1000,
        ) as response_info:
            self.page.get_by_role("button", name="登录", exact=True).click()
        login_response = response_info.value
        content_type = login_response.headers.get("content-type", "").lower()
        if "application/json" not in content_type:
            raise LecaiError("乐采网页登录未返回 JSON")
        api_data(login_response.json(), LOGIN_API)
        api_data(self._browser_request("GET", USER_API), USER_API)

    def relogin(self) -> None:
        try:
            self._new_page()
            self._login()
        except Exception as exc:
            if isinstance(exc, LecaiError):
                raise
            raise LecaiError(f"乐采网页登录失败：{exc}") from exc

    def __exit__(self, exc_type, exc, traceback) -> None:
        if self.browser is not None:
            self.browser.close()
            self.browser = None
        self.page = None
        if self.playwright is not None:
            self.playwright.stop()
            self.playwright = None

    def _browser_request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.page is None:
            raise LecaiError("乐采详情浏览器尚未启动")
        result = self.page.evaluate(
            """async ({method, path, body}) => {
            const options = {
              method,
              credentials: "include",
              headers: { "Accept": "application/json", "X-Requested-With": "XMLHttpRequest" },
            };
            if (body !== null) {
              options.headers["Content-Type"] = "application/json";
              options.body = JSON.stringify(body);
            }
            const response = await fetch(path, options);
            return response.json();
            }
            """,
            {"method": method.upper(), "path": path, "body": body},
        )
        if not isinstance(result, dict):
            raise LecaiError(f"{path}: 返回内容不是 JSON")
        return result

    def announcement_detail(self, announcement_id: str, bid_source: Any = "") -> dict[str, Any]:
        if self.page is None:
            raise LecaiError("乐采详情浏览器尚未启动")
        normalized_id = str(announcement_id or "").strip()
        if not normalized_id:
            raise ValueError("公告 ID 不能为空")
        source_segment = quote(str(bid_source or "null"), safe="")
        page_path = ANNOUNCEMENT_DETAIL_PAGE.format(
            announcement_id=quote(normalized_id, safe=""),
            bid_source=source_segment,
        )
        try:
            with self.page.expect_response(
                lambda response: (
                    ANNOUNCEMENT_DETAIL_API in response.url
                    and normalized_id in response.url
                    and "application/json" in response.headers.get("content-type", "").lower()
                ),
                timeout=self.timeout * 1000,
            ) as response_info:
                self.page.goto(
                    f"{self.base_url}{page_path}",
                    wait_until="domcontentloaded",
                    timeout=self.timeout * 1000,
                )
            response = response_info.value
            payload = response.json()
        except LecaiError:
            raise
        except Exception as exc:
            try:
                body = self.page.content()
            except Exception:
                body = ""
            if "aliyun_waf" in body or "访问验证" in body or "Access Verification" in body:
                raise LecaiChallengeRequired("乐采要求人工完成访问验证") from exc
            raise LecaiError(f"{ANNOUNCEMENT_DETAIL_API}: 完整正文读取失败：{exc}") from exc
        return api_data(payload, ANNOUNCEMENT_DETAIL_API) or {}


def build_page_payload(
    subscription: dict[str, Any],
    detail: dict[str, Any],
    page: int,
    page_size: int,
    released_time_range: str | None,
) -> dict[str, Any]:
    config = dict((detail or subscription).get("subscriptionConfig") or {})
    payload = {
        **config,
        "subscriptionId": str((detail or subscription).get("id") or subscription.get("id")),
        "curPage": page,
        "pageSize": page_size,
        "isOnlyUnRead": False,
        "isReleasedTimeDesc": True,
    }
    if released_time_range is not None:
        payload["releasedTimeRange"] = released_time_range
    else:
        payload.pop("releasedTimeRange", None)
    return payload


def flatten_item(
    item: dict[str, Any],
    subscription: dict[str, Any],
    *,
    content_is_full: bool = False,
) -> dict[str, Any]:
    row = {key: clean_value(value) for key, value in item.items()}
    row.update(extract_clean_fields(item))
    row["subscription_name"] = subscription.get("name") or ""
    row["_source_content_raw"] = extract_raw_content(item)
    row["_content_has_unresolved_private_chars"] = has_unresolved_private_chars(row["content"])
    row["_content_is_full"] = bool(
        content_is_full
        and row["content"]
        and not row["_content_has_unresolved_private_chars"]
    )
    return row
