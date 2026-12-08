"""Backend-only client for the platform's DingTalk notification service."""
from __future__ import annotations

import base64
import json
import os
import socket
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MAX_RESPONSE_BYTES = 1024 * 1024
MAX_REQUEST_BYTES = 12 * 1024 * 1024
MAX_UPLOAD_BYTES = 28 * 1024 * 1024


def dingtalk_link(url):
    """Use explicitly in native text/Markdown to request DingTalk's workbench."""
    try:
        parsed = urlsplit(url)
        parsed.port
        valid = parsed.scheme in {'http', 'https'} and parsed.hostname and not parsed.username and not parsed.password
    except (ValueError, TypeError, AttributeError):
        valid = False
    if not valid or not isinstance(url, str) or any(c.isspace() or not c.isprintable() for c in url):
        raise ValueError('Expected a full HTTP(S) URL')
    if parsed.hostname == 'applink.dingtalk.com':
        if parsed.path != '/page/link':
            return url
        query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
                 if key not in {'target', 'targetDesktop'}]
    else:
        query = [('url', url)]
    query += [('target', 'fullScreen'), ('targetDesktop', 'workbench')]
    return 'https://applink.dingtalk.com/page/link?' + urlencode(query)


class RobotMessageError(Exception):
    def __init__(self, message, *, code, status_code=503, message_request_id='', uncertain=False):
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message_request_id = message_request_id
        self.uncertain = uncertain


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RobotMessageClient:
    """Never retries or creates a message UUID on the caller's behalf.

    Persist a UUID per business notification, then keep both the UUID and payload
    unchanged until get() or a repeated send() confirms the original outcome.
    """

    def __init__(self, *, base_url=None, timeout=30):
        if base_url is None:
            base_url = os.getenv('AUTH_ROBOT_MESSAGES_URL', '').strip()
            if not base_url:
                auth_url = urlsplit(os.getenv('AUTH_INTROSPECTION_URL', 'http://auth-backend:8000/api/internal/auth/introspect'))
                base_url = urlunsplit((auth_url.scheme, auth_url.netloc, '/api/internal/robot-messages', '', ''))
        try:
            parsed = urlsplit(base_url)
            parsed.port
            valid = parsed.scheme in {'http', 'https'} and parsed.hostname and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment
        except ValueError:
            valid = False
        if not valid or not 0 < timeout <= 120:
            raise ValueError('Invalid robot service URL or timeout')
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    def _call(self, endpoint, payload, *, max_bytes=MAX_REQUEST_BYTES):
        message_request_id = str(payload.get('messageRequestId', ''))
        service = os.getenv('SERVICE_NAME', '').strip()
        secret = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET', '').strip()
        if not secret:
            secret_file = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET_FILE', '').strip()
            if secret_file:
                try:
                    secret = Path(secret_file).read_text(encoding='utf-8').strip()
                except (OSError, UnicodeError):
                    pass
        if not service or not secret:
            raise RobotMessageError('内部应用服务凭据尚未配置', code='ROBOT_SERVICE_NOT_CONFIGURED', message_request_id=message_request_id)
        try:
            raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
        except (TypeError, ValueError, UnicodeError):
            raise ValueError('Robot message payload must be valid JSON') from None
        if len(raw) > max_bytes:
            raise ValueError('Robot request exceeds the body size limit')
        request = urllib.request.Request(self.base_url + endpoint, data=raw, method='POST', headers={
            'Content-Type': 'application/json', 'X-Internal-Service': service,
            'X-Internal-Auth-Secret': secret, 'X-Request-Id': uuid.uuid4().hex,
        })
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                raw_response = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw_response) > MAX_RESPONSE_BYTES:
                    raise ValueError('Response too large')
                result = json.loads(raw_response.decode('utf-8'))
                if not isinstance(result, dict) or result.get('ok') is not True:
                    raise ValueError('Invalid service response')
                if message_request_id and result.get('messageRequestId') != message_request_id:
                    raise ValueError('Mismatched message response')
                return result
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read(MAX_RESPONSE_BYTES).decode('utf-8'))
                if not isinstance(detail, dict):
                    detail = {}
            except (ValueError, UnicodeError, OSError):
                detail = {}
            finally:
                error.close()
            raise RobotMessageError(
                str(detail.get('error') or '机器人通知服务拒绝请求'),
                code=str(detail.get('code') or 'ROBOT_REQUEST_REJECTED'), status_code=error.code,
                message_request_id=message_request_id, uncertain=error.code >= 500 or error.code in {408, 409},
            ) from None
        except (OSError, urllib.error.URLError, socket.timeout, ValueError, UnicodeError):
            description = ('素材上传未确认成功，可以重新上传；不会发送通知' if endpoint == '/media/upload'
                           else '尚未确认通知结果，请用原消息编号查询；不要生成新编号重发')
            raise RobotMessageError(description,
                                    code='ROBOT_RESULT_UNCERTAIN', message_request_id=message_request_id, uncertain=True) from None

    def send(self, *, message_request_id, content=None, content_html=None, message=None, group_ids=(), user_ids=(), business_key=''):
        if sum(value is not None for value in (content, content_html, message)) != 1:
            raise ValueError('Supply exactly one of content, content_html or message')
        if message is not None and not isinstance(message, dict):
            raise ValueError('message must be an object')
        request_id = str(uuid.UUID(str(message_request_id)))
        payload = {'messageRequestId': request_id, 'groupIds': list(group_ids), 'userIds': list(user_ids), 'businessKey': business_key}
        if message is not None:
            payload['message'] = message
        else:
            payload['contentHtml' if content_html is not None else 'content'] = content_html if content_html is not None else content
        return self._call('/send', payload)

    def get(self, message_request_id):
        return self._call('/requests/get', {'messageRequestId': str(uuid.UUID(str(message_request_id)))})

    def groups(self, *, keyword='', limit=100, offset=0):
        return self._call('/groups/query', {'keyword': keyword, 'limit': limit, 'offset': offset})

    def capabilities(self):
        return self._call('/capabilities', {})

    def upload_media(self, *, kind, file_name, data):
        if kind not in ('image', 'file', 'audio', 'video') or not isinstance(data, bytes):
            raise ValueError('Supply a supported media kind and bytes')
        limit = (2 if kind == 'audio' else 20) * 1024 * 1024
        if not 0 < len(data) <= limit:
            raise ValueError('Media is empty or exceeds its size limit')
        return self._call('/media/upload', {'kind': kind, 'fileName': file_name,
                         'contentBase64': base64.b64encode(data).decode('ascii')}, max_bytes=MAX_UPLOAD_BYTES)

    def media(self, media_id):
        return self._call('/media/get', {'mediaId': str(uuid.UUID(str(media_id)))})

    link = staticmethod(dingtalk_link)
