from __future__ import annotations

import hashlib
import os
import time
import uuid
from typing import Any

import requests


DING_APP_ACCESS_TOKEN_URL = "https://api.dingtalk.com/v1.0/oauth2/accessToken"
DING_USER_ACCESS_TOKEN_URL = "https://api.dingtalk.com/v1.0/oauth2/userAccessToken"
DING_USER_PROFILE_URL = "https://api.dingtalk.com/v1.0/contact/users/me"
DING_GET_USER_INFO_BY_CODE_URL = "https://oapi.dingtalk.com/topapi/v2/user/getuserinfo"
DING_GET_USER_DETAIL_BY_USERID_URL = "https://oapi.dingtalk.com/topapi/v2/user/get"
DING_GET_USERID_BY_UNIONID_URL = "https://oapi.dingtalk.com/topapi/user/getbyunionid"
DING_JSAPI_TICKET_URL = "https://oapi.dingtalk.com/get_jsapi_ticket"

_APP_ACCESS_TOKEN_CACHE: dict[str, Any] = {"token": "", "expires_at": 0}
_JSAPI_TICKET_CACHE: dict[str, Any] = {"ticket": "", "expires_at": 0}


class DingTalkAPIError(Exception):
    def __init__(self, message: str, *, detail: Any = None, status: int = 502):
        super().__init__(message)
        self.detail = detail
        self.status = status


def safe_json(response: requests.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return {"raw": response.text}


def get_client_config() -> tuple[str, str]:
    client_id = os.getenv("DINGTALK_CLIENT_ID", "").strip()
    client_secret = os.getenv("DINGTALK_CLIENT_SECRET", "").strip()
    return client_id, client_secret


def get_jsapi_app_config() -> tuple[str, str]:
    corp_id = os.getenv("DINGTALK_CORP_ID", "").strip()
    agent_id = os.getenv("DINGTALK_AGENT_ID", "").strip()
    return corp_id, agent_id


def _pick_first(*values: Any) -> Any:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return None


def _require_client_config() -> tuple[str, str]:
    client_id, client_secret = get_client_config()
    if not client_id or not client_secret:
        raise DingTalkAPIError(
            "Server missing DINGTALK_CLIENT_ID or DINGTALK_CLIENT_SECRET",
            status=500,
        )
    return client_id, client_secret


def _request_json(method: str, url: str, **kwargs: Any) -> tuple[requests.Response, Any]:
    try:
        response = requests.request(method, url, timeout=10, **kwargs)
    except requests.RequestException as exc:
        raise DingTalkAPIError(f"Failed to request DingTalk API: {exc}") from exc

    return response, safe_json(response)


def _get_user_access_token(auth_code: str) -> str:
    client_id, client_secret = _require_client_config()
    response, payload = _request_json(
        "POST",
        DING_USER_ACCESS_TOKEN_URL,
        json={
            "clientId": client_id,
            "clientSecret": client_secret,
            "code": auth_code,
            "grantType": "authorization_code",
        },
    )
    if response.status_code >= 400:
        raise DingTalkAPIError(
            "DingTalk user access token request failed",
            detail=payload,
        )

    access_token = payload.get("accessToken") or payload.get("access_token")
    if not access_token:
        raise DingTalkAPIError(
            "No user access token in DingTalk response",
            detail=payload,
        )
    return access_token


def _get_app_access_token() -> str:
    now = int(time.time())
    cached_token = str(_APP_ACCESS_TOKEN_CACHE.get("token") or "")
    if cached_token and int(_APP_ACCESS_TOKEN_CACHE.get("expires_at") or 0) > now:
        return cached_token

    client_id, client_secret = _require_client_config()
    response, payload = _request_json(
        "POST",
        DING_APP_ACCESS_TOKEN_URL,
        json={
            "appKey": client_id,
            "appSecret": client_secret,
        },
    )
    if response.status_code >= 400:
        raise DingTalkAPIError(
            "DingTalk app access token request failed",
            detail=payload,
        )

    access_token = payload.get("accessToken") or payload.get("access_token")
    if not access_token:
        raise DingTalkAPIError(
            "No app access token in DingTalk response",
            detail=payload,
        )
    expires_in = int(_pick_first(payload.get("expireIn"), payload.get("expiresIn"), payload.get("expires_in"), 7200) or 7200)
    _APP_ACCESS_TOKEN_CACHE["token"] = access_token
    _APP_ACCESS_TOKEN_CACHE["expires_at"] = now + max(60, expires_in - 120)
    return access_token


def _get_jsapi_ticket(app_access_token: str) -> str:
    now = int(time.time())
    cached_ticket = str(_JSAPI_TICKET_CACHE.get("ticket") or "")
    if cached_ticket and int(_JSAPI_TICKET_CACHE.get("expires_at") or 0) > now:
        return cached_ticket

    response, payload = _request_json(
        "GET",
        f"{DING_JSAPI_TICKET_URL}?access_token={app_access_token}",
    )
    errcode = payload.get("errcode") if isinstance(payload, dict) else None
    if response.status_code >= 400 or errcode not in (0, "0"):
        raise DingTalkAPIError(
            "DingTalk JSAPI ticket request failed",
            detail=payload,
        )

    ticket = payload.get("ticket") if isinstance(payload, dict) else ""
    if not ticket:
        raise DingTalkAPIError(
            "No JSAPI ticket in DingTalk response",
            detail=payload,
        )
    expires_in = int(_pick_first(payload.get("expires_in"), payload.get("expireIn"), payload.get("expiresIn"), 7200) or 7200)
    _JSAPI_TICKET_CACHE["ticket"] = ticket
    _JSAPI_TICKET_CACHE["expires_at"] = now + max(60, expires_in - 120)
    return str(ticket)


def build_jsapi_config(url: str, js_api_list: list[str] | None = None) -> dict[str, Any]:
    normalized_url = str(url or "").split("#", 1)[0].strip()
    if not normalized_url:
        raise DingTalkAPIError("Missing JSAPI signature URL", status=400)

    app_access_token = _get_app_access_token()
    ticket = _get_jsapi_ticket(app_access_token)
    nonce_str = uuid.uuid4().hex
    timestamp = int(time.time())
    plain = f"jsapi_ticket={ticket}&noncestr={nonce_str}&timestamp={timestamp}&url={normalized_url}"
    signature = hashlib.sha1(plain.encode("utf-8")).hexdigest()
    corp_id, agent_id = get_jsapi_app_config()

    return {
        "corpId": corp_id,
        "agentId": agent_id,
        "timeStamp": timestamp,
        "nonceStr": nonce_str,
        "signature": signature,
        "url": normalized_url,
        "jsApiList": js_api_list or [],
    }


def _get_user_profile_by_user_access_token(access_token: str) -> dict[str, Any]:
    response, payload = _request_json(
        "GET",
        DING_USER_PROFILE_URL,
        headers={"x-acs-dingtalk-access-token": access_token},
    )
    if response.status_code >= 400:
        raise DingTalkAPIError(
            "DingTalk user info request failed",
            detail=payload,
        )
    return payload if isinstance(payload, dict) else {"raw": payload}


def _get_user_identity_by_login_code(app_access_token: str, auth_code: str) -> dict[str, Any]:
    response, payload = _request_json(
        "POST",
        f"{DING_GET_USER_INFO_BY_CODE_URL}?access_token={app_access_token}",
        json={"code": auth_code},
    )
    errcode = payload.get("errcode") if isinstance(payload, dict) else None
    if response.status_code >= 400 or errcode not in (0, "0"):
        raise DingTalkAPIError(
            "DingTalk get user info by code request failed",
            detail=payload,
        )

    result = payload.get("result") if isinstance(payload, dict) else None
    if not isinstance(result, dict):
        raise DingTalkAPIError(
            "DingTalk get user info by code response is missing result",
            detail=payload,
        )
    return result


def _get_user_detail_by_userid(app_access_token: str, userid: str) -> dict[str, Any]:
    response, payload = _request_json(
        "POST",
        f"{DING_GET_USER_DETAIL_BY_USERID_URL}?access_token={app_access_token}",
        json={
            "userid": userid,
            "language": "zh_CN",
        },
    )
    errcode = payload.get("errcode") if isinstance(payload, dict) else None
    if response.status_code >= 400 or errcode not in (0, "0"):
        raise DingTalkAPIError(
            "DingTalk user detail request failed",
            detail=payload,
        )

    result = payload.get("result") if isinstance(payload, dict) else None
    if not isinstance(result, dict):
        raise DingTalkAPIError(
            "DingTalk user detail response is missing result",
            detail=payload,
        )
    return result


def _get_userid_by_unionid(app_access_token: str, unionid: str) -> str:
    response, payload = _request_json(
        "POST",
        f"{DING_GET_USERID_BY_UNIONID_URL}?access_token={app_access_token}",
        json={"unionid": unionid},
    )
    errcode = payload.get("errcode") if isinstance(payload, dict) else None
    if response.status_code >= 400 or errcode not in (0, "0"):
        raise DingTalkAPIError(
            "DingTalk get userid by unionid request failed",
            detail=payload,
        )

    result = payload.get("result") if isinstance(payload, dict) else None
    if not isinstance(result, dict):
        raise DingTalkAPIError(
            "DingTalk get userid by unionid response is missing result",
            detail=payload,
        )

    userid = _pick_first(result.get("userid"), result.get("userId"))
    if not userid:
        raise DingTalkAPIError(
            "DingTalk get userid by unionid response is missing userid",
            detail=payload,
        )
    return str(userid)


def _normalize_user_payload(
    primary_payload: dict[str, Any],
    *,
    login_type: str,
    reason: str,
    raw: Any,
    access_token: str,
    access_token_type: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    extra = extra or {}

    raw_profile = raw.get("profile", {}) if isinstance(raw, dict) else {}
    raw_detail = raw.get("detail", {}) if isinstance(raw, dict) else {}

    avatar_url = _pick_first(
        primary_payload.get("avatarUrl"),
        primary_payload.get("avatar"),
        primary_payload.get("avatar_url"),
        extra.get("avatarUrl"),
        extra.get("avatar"),
        extra.get("avatar_url"),
        raw_profile.get("avatarUrl") if isinstance(raw_profile, dict) else None,
        raw_profile.get("avatar") if isinstance(raw_profile, dict) else None,
        raw_profile.get("avatar_url") if isinstance(raw_profile, dict) else None,
        raw_detail.get("avatarUrl") if isinstance(raw_detail, dict) else None,
        raw_detail.get("avatar") if isinstance(raw_detail, dict) else None,
        raw_detail.get("avatar_url") if isinstance(raw_detail, dict) else None,
    )

    result = {
        "loginType": login_type,
        "reason": reason,
        "accessToken": access_token,
        "accessTokenType": access_token_type,
        "userId": _pick_first(
            primary_payload.get("userid"),
            primary_payload.get("userId"),
            extra.get("userid"),
            extra.get("userId"),
        ),
        "unionId": _pick_first(
            primary_payload.get("unionId"),
            primary_payload.get("union_id"),
            primary_payload.get("unionid"),
            extra.get("unionId"),
            extra.get("union_id"),
            extra.get("unionid"),
        ),
        "phone": _pick_first(
            primary_payload.get("mobile"),
            primary_payload.get("phoneNumber"),
            primary_payload.get("phone"),
            extra.get("mobile"),
            extra.get("phoneNumber"),
            extra.get("phone"),
        ),
        "nick": _pick_first(
            primary_payload.get("nick"),
            primary_payload.get("name"),
            extra.get("nick"),
            extra.get("name"),
        ),
        "stateCode": _pick_first(
            primary_payload.get("stateCode"),
            primary_payload.get("state_code"),
            extra.get("stateCode"),
            extra.get("state_code"),
        ),
        "avatarUrl": avatar_url or "",
        "raw": raw,
    }

    optional_fields = {
        "name": _pick_first(primary_payload.get("name"), extra.get("name")),
        "deviceId": _pick_first(
            primary_payload.get("deviceId"),
            primary_payload.get("device_id"),
            extra.get("deviceId"),
            extra.get("device_id"),
        ),
        "sys": _pick_first(primary_payload.get("sys"), extra.get("sys")),
        "sysLevel": _pick_first(
            primary_payload.get("sysLevel"),
            primary_payload.get("sys_level"),
            extra.get("sysLevel"),
            extra.get("sys_level"),
        ),
        "associatedUnionId": _pick_first(
            primary_payload.get("associatedUnionId"),
            primary_payload.get("associated_unionid"),
            primary_payload.get("associatedUnionid"),
            extra.get("associatedUnionId"),
            extra.get("associated_unionid"),
            extra.get("associatedUnionid"),
        ),
        "openId": _pick_first(
            primary_payload.get("openId"),
            primary_payload.get("open_id"),
            extra.get("openId"),
            extra.get("open_id"),
        ),
    }

    for key, value in optional_fields.items():
        if value not in (None, ""):
            result[key] = value

    return result


def login_with_scan_code(auth_code: str) -> dict[str, Any]:
    access_token = _get_user_access_token(auth_code)
    user_payload = _get_user_profile_by_user_access_token(access_token)
    userid = _pick_first(user_payload.get("userid"), user_payload.get("userId"))
    unionid = _pick_first(
        user_payload.get("unionId"),
        user_payload.get("union_id"),
        user_payload.get("unionid"),
    )
    app_access_token = ""
    detail_payload: dict[str, Any] = {}
    userid_lookup_error: dict[str, Any] | None = None
    detail_error: dict[str, Any] | None = None

    if not userid and unionid:
        try:
            app_access_token = _get_app_access_token()
            userid = _get_userid_by_unionid(app_access_token, str(unionid))
        except DingTalkAPIError as exc:
            userid_lookup_error = {
                "error": str(exc),
                "detail": exc.detail,
            }

    if userid:
        try:
            if not app_access_token:
                app_access_token = _get_app_access_token()
            detail_payload = _get_user_detail_by_userid(app_access_token, str(userid))
        except DingTalkAPIError as exc:
            detail_error = {
                "error": str(exc),
                "detail": exc.detail,
            }

    primary_payload = detail_payload or user_payload
    result = _normalize_user_payload(
        primary_payload,
        login_type="scan",
        reason="scan login succeeded",
        raw={
            "profile": user_payload,
            "detail": detail_payload,
            "useridLookupError": userid_lookup_error,
            "detailError": detail_error,
        },
        access_token=access_token,
        access_token_type="user",
        extra={
            **user_payload,
            **({"userid": str(userid)} if userid else {}),
        },
    )
    if userid_lookup_error is not None:
        result["detailWarning"] = "DingTalk userid lookup by unionid request failed"
        result["reason"] = "scan login succeeded, but userid lookup request failed"
    elif detail_error is not None:
        result["detailWarning"] = "DingTalk user detail request failed"
        result["reason"] = "scan login succeeded, but user detail request failed"
    return result


def login_with_workbench_code(auth_code: str) -> dict[str, Any]:
    app_access_token = _get_app_access_token()
    identity_payload = _get_user_identity_by_login_code(app_access_token, auth_code)
    userid = _pick_first(identity_payload.get("userid"), identity_payload.get("userId"))
    detail_payload: dict[str, Any] = {}
    detail_error: dict[str, Any] | None = None
    if userid:
        try:
            detail_payload = _get_user_detail_by_userid(app_access_token, str(userid))
        except DingTalkAPIError as exc:
            detail_error = {
                "error": str(exc),
                "detail": exc.detail,
            }

    primary_payload = detail_payload or identity_payload
    result = _normalize_user_payload(
        primary_payload,
        login_type="workbench",
        reason="workbench login succeeded",
        raw={
            "identity": identity_payload,
            "detail": detail_payload,
            "detailError": detail_error,
        },
        access_token=app_access_token,
        access_token_type="app",
        extra=identity_payload,
    )
    if detail_error is not None:
        result["detailWarning"] = "DingTalk user detail request failed"
        result["reason"] = "workbench login succeeded, but user detail request failed"
    return result
