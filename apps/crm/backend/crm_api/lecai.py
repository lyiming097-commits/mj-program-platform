"""Minimal Lecai API client used by the CRM procurement sync command."""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import requests


BASE_URL = "https://bx.lecaiyun.com"
SUBSCRIPTION_PAGE = "/bx-index/work-bench/subscription-list"
LOGIN_API = "/api/biz-data/superBid/user/login/zcy"
USER_API = "/api/biz-data/superBid/user/basic"
SUBSCRIPTIONS_API = "/api/biz-data/superBid/workbench/p1/subscriptions/v2"
SUBSCRIPTION_DETAIL_API = "/api/biz-data/superBid/workbench/p1/subscription/{subscription_id}"
SUBSCRIPTION_ITEMS_API = "/api/biz-data/superBid/workbench/p1/subscription/v2/page"

TAG_RE = re.compile(r"<[^>]+>")
PRIVATE_CHAR_RE = re.compile(r"[\ue000-\uf8ff]")


class LecaiError(RuntimeError):
    pass


@dataclass
class Credentials:
    username: str
    password: str


def read_credentials(path: Path | None) -> Credentials:
    username = os.getenv("LECAI_USERNAME")
    password = os.getenv("LECAI_PASSWORD")
    if username and password:
        return Credentials(username=username.strip(), password=password.strip())

    if not path or not path.exists():
        raise FileNotFoundError(
            "No Lecai credentials found. Configure the CRM lecai-credentials secret."
        )
    lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    if len(lines) < 2:
        raise ValueError(f"Credential file {path} must contain username and password on separate lines.")
    return Credentials(username=lines[0], password=lines[1])


def normalize_text(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    value = TAG_RE.sub("", value)
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[ \t]+", " ", value).strip()


def clean_value(value: Any) -> Any:
    value = normalize_text(value)
    if isinstance(value, str) and PRIVATE_CHAR_RE.search(value):
        return ""
    return value


def first_clean(*values: Any) -> str:
    for value in values:
        normalized = clean_value(value)
        if isinstance(normalized, str) and normalized:
            return normalized
    return ""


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
    content = first_clean(item.get("annContentHighLight"), item.get("content"))
    title = first_clean(item.get("announcementTitle"), item.get("annTitleHighLight"))

    purchaser_name = first_clean(item.get("purchaserOrgNameKey"), item.get("purchaserOrgName"))
    if not purchaser_name and content:
        purchaser_name = extract_first(
            content,
            [
                r"采购人（甲方）[:：]\s*(.+?)(?:\s+地\s*址[:：]|\s+联系方式[:：]|$)",
                r"采购人信息\s*名\s*称[:：]\s*(.+?)(?:\s+地\s*址[:：]|\s+联系方式[:：]|$)",
                r"采购单位[:：]\s*(.+?)(?:\s+地\s*址[:：]|\s+联系方式[:：]|$)",
                r"采购人[:：]\s*(.+?)(?:\s+地\s*址[:：]|\s+联系方式[:：]|$)",
            ],
        )

    supplier_name = first_clean(item.get("bidSupplierOrgName"))
    if not supplier_name and content:
        supplier_name = extract_first(
            content,
            [
                r"供应商（乙方）[:：]\s*(.+?)(?:\s+地\s*址[:：]|\s+联系方式[:：]|$)",
                r"中标（成交）供应商名称[:：]\s*(.+?)(?:\s+中标|$)",
                r"供应商名称[:：]\s*(.+?)(?:\s+地址[:：]|\s+地\s*址[:：]|\s+联系方式[:：]|$)",
            ],
        )

    return {
        "announcementTitle": title,
        "projectCode": first_clean(item.get("projectCode"))
        or extract_first(
            content,
            [r"项目编号[:：]\s*([^\s，,。；;]+)", r"合同编号[:：]\s*([^\s，,。；;]+)"],
        ),
        "projectName": first_clean(item.get("projectName"))
        or extract_first(
            content,
            [
                r"项目名称[:：]\s*(.+?)(?=\s+(?:[一二三四五六七八九十]+[、.．]|预算金额|最高限价|采购需求|本项目|合同履约|采购人|获取招标)|$)",
                r"合同名称[:：]\s*(.+?)(?=\s+(?:[一二三四五六七八九十]+[、.．]|项目编号|合同主体)|$)",
            ],
        ),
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
        message = payload.get("message") or payload.get("msg") or payload.get("error") or "request failed"
        raise LecaiError(f"{path}: {message}")
    return payload.get("data")


class LecaiClient:
    def __init__(self, base_url: str = BASE_URL, timeout: float = 30, trust_env: bool = False) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.trust_env = trust_env
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
                ),
                "Accept": "application/json, text/plain, */*",
                "X-Requested-With": "XMLHttpRequest",
                "Origin": self.base_url,
                "Referer": f"{self.base_url}{SUBSCRIPTION_PAGE}",
            }
        )

    def url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        response = self.session.request(method, self.url(path), timeout=self.timeout, **kwargs)
        response.raise_for_status()
        try:
            return response.json()
        except ValueError as exc:
            raise LecaiError(f"{path}: non-JSON response: {response.text[:200]}") from exc

    def warmup(self) -> None:
        response = self.session.get(self.url(SUBSCRIPTION_PAGE), timeout=self.timeout)
        if response.status_code != 404:
            response.raise_for_status()

    def login(self, credentials: Credentials) -> None:
        self.warmup()
        payload = {
            "name": credentials.username,
            "password": credentials.password,
            "inviteCode": None,
            "inviteEnv": None,
            "channelCode": None,
            "ocpcString": None,
        }
        api_data(self.request("POST", LOGIN_API, json=payload), LOGIN_API)
        user = api_data(self.request("GET", USER_API), USER_API)
        name = user.get("name") or user.get("zcyAccountName") or credentials.username
        print(f"Logged in as {name}", file=sys.stderr)

    def subscriptions(self) -> list[dict[str, Any]]:
        return api_data(self.request("GET", SUBSCRIPTIONS_API), SUBSCRIPTIONS_API) or []

    def subscription_detail(self, subscription_id: str) -> dict[str, Any]:
        path = SUBSCRIPTION_DETAIL_API.format(subscription_id=subscription_id)
        return api_data(self.request("GET", path), path) or {}

    def subscription_items(self, payload: dict[str, Any]) -> dict[str, Any]:
        return api_data(self.request("POST", SUBSCRIPTION_ITEMS_API, json=payload), SUBSCRIPTION_ITEMS_API) or {}


def build_page_payload(
    subscription: dict[str, Any],
    detail: dict[str, Any],
    page: int,
    page_size: int,
    only_unread: bool,
    is_released_time_desc: bool,
    released_time_range: str | None,
    keep_config_released_time_range: bool,
) -> dict[str, Any]:
    config = dict((detail or subscription).get("subscriptionConfig") or {})
    subscription_id = str((detail or subscription).get("id") or subscription.get("id"))
    payload = {
        **config,
        "subscriptionId": subscription_id,
        "curPage": page,
        "pageSize": page_size,
        "isOnlyUnRead": only_unread,
        "isReleasedTimeDesc": is_released_time_desc,
    }
    if released_time_range is not None:
        payload["releasedTimeRange"] = released_time_range
    elif not keep_config_released_time_range:
        payload.pop("releasedTimeRange", None)
    return payload


def flatten_item(item: dict[str, Any], subscription: dict[str, Any]) -> dict[str, Any]:
    row = {key: clean_value(value) for key, value in item.items()}
    row.update(extract_clean_fields(item))
    row["subscription_id"] = str(subscription.get("id") or "")
    row["subscription_name"] = subscription.get("name") or ""
    return row
