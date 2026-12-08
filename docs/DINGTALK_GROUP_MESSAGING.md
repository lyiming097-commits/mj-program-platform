# 钉钉群消息与私聊接入指南

本文供迈杰平台其他应用接入钉钉群通知使用。已于 **2026-10-19 14:36:29（北京时间）**，使用企业内部应用机器人向“渠道销售部”群发送一条文本消息，钉钉返回 HTTP 200 和消息回执。

同一机器人已于 **2026-10-19 18:39:37（北京时间）**完成员工私聊发送验证。私聊接口和示例见第 8 节。

当前已验证钉钉官方发送接口，并实现 Auth 后台的手动机器人群发页面（发送历史、新增发送和权限管理），见 [手动群发页面与浏览器 API](../apps/auth/ROBOT_MESSAGES.md)。内部应用请统一使用已部署的 [机器人通知内部接口及 Python 封装](ROBOT_NOTIFICATIONS_INTERNAL_API.md)，由 Auth 管理钉钉凭据、发送队列和历史。服务不接收聊天回复；下文直接调用钉钉的代码用于说明底层协议。

## 1. 已验证的配置

| 项目 | 值或说明 |
| --- | --- |
| 接入类型 | 企业内部应用机器人 |
| `robotCode` | `dingnkk0yssd8zyuwcif` |
| 对应应用 `ClientId` / `AppKey` | `dingnkk0yssd8zyuwcif`；本次与 `robotCode` 相同 |
| 目标群名 | 渠道销售部 |
| 目标群 `openConversationId` | `cidPe3RN6kWkHXzAgEcFS3qDA==` |
| 消息类型 | 纯文本，`msgKey=sampleText` |
| 发送接口 | `POST https://api.dingtalk.com/v1.0/robot/groupMessages/send` |
| 所需接口权限 | 企业内机器人发送消息权限 |
| 应用 Secret | 已配置于服务器，本文不记录实际值 |

本次发送内容：

> 【迈杰平台】钉钉群消息连通测试，请忽略。

本次回执 `processQueryKey`：

```text
RBDTqGnChyevGzPhpBp9HS3rdZJy8zWC7GhAy/D7Yz8=
```

该回执用于关联本次发送，可供后续查询已读状态或撤回使用；不作为新消息的发送参数或业务幂等键复用。HTTP 200 且返回有效 `processQueryKey` 表示钉钉受理了发送，不代表所有群成员已经阅读。

这条通道使用应用的访问令牌，**无需群自定义机器人的 Webhook 或 SEC 加签密钥**。群名只供展示和人工核对；发送时传完整的 `openConversationId` 字符串，保留其中的 `==`，不能传群名、普通群号或部门 ID。

## 2. 其他应用怎么接

多个业务软件可以使用同一个钉钉应用机器人。继续使用上面的机器人和群时，需使用该机器人的同一组 `AppKey` / `AppSecret` 获取令牌，再调用发送接口；不需要每个软件都创建一个新机器人。

如果业务软件改用另一个钉钉应用，应使用新应用自己的凭据和对应 `robotCode`，开通发送权限、发布应用、将新机器人加入目标群，并重新验证群 ID 的可用性。不同应用的令牌与机器人编码不能混用。

建议接入流程：

```mermaid
flowchart LR
    A[业务事件，例如审批通过] --> B[业务后端校验权限并提交业务记录]
    B --> C[后台通知任务]
    C --> D[获取或复用钉钉应用访问令牌]
    D --> E[调用群消息发送接口]
    E --> F[记录发送状态和回执]
```

在本仓库内落地时：

- 发送逻辑放在服务端，前端不持有 `AppSecret` 或 `accessToken`。业务后端按自己的权限决定谁能触发通知、能通知哪些群。
- 单个应用先接入时，可在该应用后端实现客户端，通过自己的 `app.manifest.yaml` 声明 Secret 挂载及配置。复用现有钉钉应用凭据时，由运维将经授权的凭据配置到目标服务。
- 多应用共用时，可后续建设独立通知服务，集中管理凭据、群映射和发送记录；业务应用经服务认证调用它。此项是建设建议，**目前没有可直接调用的内部消息端点**。
- 不从其他应用直接导入 `apps/auth` 内部 Python 模块，也不读取 Auth 数据库或硬编码读取 Auth 的 Secret 文件路径。需要抽取共享客户端时，放入 `packages/` 并由应用显式使用。

现有凭据由 Auth 清单声明，运维配置来源是 `secrets/apps/auth/dingtalk-client.secret`。该路径仅用于定位已有配置，不是其他业务应用的运行时依赖。真实 Secret 不写入文档、源码、普通 `.env` 文件或 Git。

## 3. 运行配置

下面的变量名用于本文示例。目标群建议使用业务配置键管理，例如 `channel-sales`，并保存群 ID 与展示名称的映射。

```dotenv
DINGTALK_CLIENT_ID=dingnkk0yssd8zyuwcif
DINGTALK_ROBOT_CODE=dingnkk0yssd8zyuwcif
DINGTALK_GROUP_OPEN_CONVERSATION_ID=cidPe3RN6kWkHXzAgEcFS3qDA==
```

Secret 通过文件挂载，运行时提供 `DINGTALK_CLIENT_SECRET_FILE`，其值是**当前服务容器内的实际挂载路径**。该文件只包含对应钉钉应用的 `AppSecret`。本文示例主动读取 `_FILE`，不依赖应用启动脚本把 Secret 展开为环境变量。

平台内通过目标应用清单声明挂载，并按平台部署流程生成运行配置；不要手工修改根 Compose。服务端和本地开发分别使用各自环境配置。机器人及应用需已发布，目标群中需已添加该机器人；若开放平台配置了服务器出口 IP 白名单，新部署环境也需满足该配置。

## 4. 官方接口

### 4.1 获取应用访问令牌

```http
POST https://api.dingtalk.com/v1.0/oauth2/accessToken
Content-Type: application/json

{
  "appKey": "dingnkk0yssd8zyuwcif",
  "appSecret": "<从当前服务的 Secret 文件读取>"
}
```

成功响应中读取 `accessToken` 和 `expireIn`。`expireIn` 是有效秒数，按返回值缓存并提前刷新，不硬编码令牌或假定固定有效期。不应为每条消息重新获取令牌。

### 4.2 发送文本消息

```http
POST https://api.dingtalk.com/v1.0/robot/groupMessages/send
Content-Type: application/json
x-acs-dingtalk-access-token: <accessToken>

{
  "robotCode": "dingnkk0yssd8zyuwcif",
  "openConversationId": "cidPe3RN6kWkHXzAgEcFS3qDA==",
  "msgKey": "sampleText",
  "msgParam": "{\"content\":\"【迈杰平台】钉钉群消息连通测试，请忽略。\"}"
}
```

`msgParam` 必须是 **JSON 编码后的字符串**，不是嵌套 JSON 对象。官方限制该字符串不超过 15000 字节；中文内容按 UTF-8 字节数计算。发送成功后保存返回的 `processQueryKey`。

本次验证的是直接加入群的应用机器人。若通过“群聊酷应用”安装机器人，接口还要求传入对应 `coolAppCode`，需另行接入验证。本接口暂不支持通过消息参数实现 @成员 或 @所有人。

## 5. Python 接入示例

依赖 `requests`。将以下代码保存到目标应用后端，例如 `dingtalk_messages.py`，并将依赖纳入该应用的依赖管理。示例适合串行后台任务，客户端实例应复用以利用令牌缓存；多进程分别缓存，高并发场景再集中管理令牌。

代码只读取当前服务配置的 Secret 文件；发送请求只执行一次。获取令牌失败时尚未发送消息；发送阶段的网络异常、服务端异常或缺失有效回执记为结果未知，交由业务任务处理。

```python
import argparse
import json
import os
import time
from pathlib import Path

import requests


class DingTalkError(RuntimeError):
    def __init__(self, state, stage, code, http_status=None):
        self.state = state  # failed：明确失败；unknown：发送结果未知
        self.stage = stage
        self.code = code
        self.http_status = http_status
        # 不包含请求头、Secret、令牌或服务端原始响应。
        super().__init__(f"{stage}: {state}, code={code}, http={http_status}")


class DingTalkMessages:
    def __init__(self):
        self.app_key = os.environ["DINGTALK_CLIENT_ID"].strip()
        self.robot_code = os.environ["DINGTALK_ROBOT_CODE"].strip()
        self.secret = Path(
            os.environ["DINGTALK_CLIENT_SECRET_FILE"]
        ).read_text().strip()
        if not all((self.app_key, self.robot_code, self.secret)):
            raise ValueError("钉钉应用配置不完整")
        self.session = requests.Session()  # 不配置自动重试 POST
        self.token = ""
        self.token_deadline = 0.0

    def _post(self, path, payload, *, stage, headers=None):
        try:
            response = self.session.post(
                "https://api.dingtalk.com" + path,
                json=payload,
                headers=headers,
                timeout=(5, 15),
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            state = "unknown" if stage == "send" else "failed"
            raise DingTalkError(state, stage, type(exc).__name__) from None
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if response.status_code != 200:
            code = body.get("code") or "http_error"
            uncertain = response.status_code >= 500 or code == "unknown.send.result"
            state = "unknown" if stage == "send" and uncertain else "failed"
            raise DingTalkError(state, stage, code, response.status_code)
        return body

    def _access_token(self):
        if self.token and time.monotonic() < self.token_deadline:
            return self.token
        started_at = time.monotonic()
        body = self._post(
            "/v1.0/oauth2/accessToken",
            {"appKey": self.app_key, "appSecret": self.secret},
            stage="token",
        )
        token = body.get("accessToken")
        try:
            lifetime = int(body.get("expireIn", 0))
        except (TypeError, ValueError):
            lifetime = 0
        if not token or lifetime <= 0:
            raise DingTalkError("failed", "token", "invalid_token_response", 200)
        self.token = token
        self.token_deadline = started_at + max(0, lifetime - 120)
        return token

    def send_text(self, open_conversation_id, content):
        if not open_conversation_id or not content.strip():
            raise ValueError("目标群 ID 和消息内容不能为空")
        msg_param = json.dumps({"content": content}, ensure_ascii=False)
        if len(msg_param.encode("utf-8")) > 15000:
            raise ValueError("msgParam 超过 15000 字节")
        token = self._access_token()
        body = self._post(
            "/v1.0/robot/groupMessages/send",
            {
                "robotCode": self.robot_code,
                "openConversationId": open_conversation_id,
                "msgKey": "sampleText",
                "msgParam": msg_param,
            },
            stage="send",
            headers={"x-acs-dingtalk-access-token": token},
        )
        receipt = body.get("processQueryKey")
        if not receipt:
            raise DingTalkError("unknown", "send", "missing_process_query_key", 200)
        return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="向配置的钉钉群发送一条文本消息")
    parser.add_argument("text", help="实际发送到群里的文本")
    args = parser.parse_args()
    client = DingTalkMessages()
    try:
        receipt = client.send_text(
            os.environ["DINGTALK_GROUP_OPEN_CONVERSATION_ID"], args.text
        )
    except DingTalkError as exc:
        print(json.dumps({"status": exc.state, "stage": exc.stage,
                          "code": exc.code, "httpStatus": exc.http_status},
                         ensure_ascii=False))
        raise SystemExit(1)
    print(json.dumps({"status": "accepted", "processQueryKey": receipt},
                     ensure_ascii=False))
```

配置好运行环境后，下面的命令会**真实发送一条消息**，仅在需要联调时执行：

```bash
python dingtalk_messages.py '【迈杰平台】钉钉群消息连通测试，请忽略。'
```

在业务后台任务中导入 `DingTalkMessages` 并调用 `send_text(group_id, content)` 即可。目标群应从后端维护的已授权群配置中选择，不把任意前端提交的群 ID 直接交给客户端发送。

## 6. 新群如何接入和取得群 ID

“渠道销售部”已经完成以下步骤，后续向该群发送时直接使用已保存的 ID，**无需每次 @机器人，也无需为主动发送持续运行 Stream 连接**。

对新的目标群：

1. 在钉钉开发者后台检查对应应用的机器人能力、发送权限和发布状态。
2. 打开目标群，进入“群设置 → 智能群助手 / 机器人 → 添加机器人”，搜索机器人名称并添加。搜不到时检查应用发布及可见范围；无权限时由群主或管理员操作。
3. 取得目标群的 `openConversationId`，采用下面任意一种方式。
4. 核对群名及 ID 后，保存映射，发送一条明确标注的测试消息并记录回执。

### 方法 A：通过机器人接收回调

本次验证采用此方式：

1. 在机器人配置中选择 **Stream 消息接收模式**并按后台要求保存、发布。
2. 使用同一组应用凭据启动 Stream 客户端，订阅 `CALLBACK` 类型的 `/v1.0/im/bot/messages/get`。可使用钉钉官方 `dingtalk-stream` SDK。
3. **先确认客户端连接成功**，再在目标群中真正选中并 @该机器人，发送“连通测试”。只输入普通文字形式的机器人名称不等于 @。
4. 在回调中核对 `robotCode`、`conversationType == "2"`、`isInAtList` 和 `conversationTitle`；取其中的 **`conversationId` 作为发送接口的 `openConversationId`**。
5. 保存群映射后可以停止临时接收程序。新群存在同名情况时，还需结合操作人确认目标，不能只凭群名自动绑定。

本次已取得并核对的关键回调字段：

```json
{
  "robotCode": "dingnkk0yssd8zyuwcif",
  "conversationType": "2",
  "conversationTitle": "渠道销售部",
  "conversationId": "cidPe3RN6kWkHXzAgEcFS3qDA==",
  "isInAtList": true
}
```

若已有 HTTP 回调服务，也可以从该服务收到的机器人群消息中取得会话 ID，无需为了取 ID 改变现有接收架构。回调中的 `sessionWebhook` 是有时效的会话回复凭据，不作为长期群配置保存或输出到日志。

### 方法 B：通过钉钉客户端选择会话

在钉钉内打开应用页面，调用官方 `chooseChat` JSAPI，让用户选择目标群，并按该接口返回字段取得群标识。如果取得的是 `chatId`，再调用：

```http
POST https://api.dingtalk.com/v1.0/im/chat/{chatId}/convertToOpenConversationId
x-acs-dingtalk-access-token: <accessToken>
Content-Type: application/json
```

该转换接口需“钉钉群基础信息读权限”，读取响应中的 `openConversationId`。此客户端选群方式未在本次验证中执行，接入时按 JSAPI 文档完成钉钉客户端环境和鉴权配置。

## 7. 业务接入时的发送记录和失败处理

发送通知放在业务事务成功提交之后。对不能丢失的通知，可在业务事务中写入待发送记录，再由后台任务发送；不要在数据库事务尚未提交时先向群里通知“操作成功”。

建议发送记录至少保存：业务应用、业务记录 ID、事件类型、目标群 ID、消息摘要、发送状态、尝试时间、HTTP 状态、钉钉错误码和成功回执 `processQueryKey`。不记录 Secret、令牌、完整请求头或会话 Webhook。

| 状态 | 含义 | 后续处理 |
| --- | --- | --- |
| 待发送 | 业务事件已产生，尚未调用发送接口 | 后台任务认领发送 |
| 已受理 | HTTP 200 且返回有效 `processQueryKey` | 保存回执，不再次发送同一业务通知 |
| 明确失败 | 未取得令牌，或钉钉明确拒绝发送 | 修复权限、配置或按限流要求处理后再尝试 |
| 结果未知 | 发送时超时、连接中断、5xx、`unknown.send.result` 或成功响应缺少回执 | 先核实群内消息与记录，避免自动重发造成重复 |

官方发送参数中没有本文可用的业务幂等键。业务端需以“业务记录 + 事件类型 + 目标群 ID + 必要的事件版本”建立唯一通知键，防止按钮重复点击、任务并发或队列重复投递产生多条消息。发送成功后进程崩溃仍可能留下结果未知的窗口，单靠本地唯一键不能保证远端恰好发送一次。

常见问题：

| 现象 / 错误码 | 检查项 |
| --- | --- |
| `invalidParameter.robotCode.auth` | 获取令牌的应用与 `robotCode` 是否对应 |
| `invalidParameter.robotCode.notExsit`、`resource.not.found` | 机器人编码、发布状态及目标群内是否存在该机器人 |
| `invalid.openConversationId`、`cidEncryptError` | 是否误传群名、普通群号或 `chatId`，ID 是否被截断或改写 |
| `auth.error`、`unauthorized` 或权限相关 403 | 是否开通“企业内机器人发送消息权限”，应用及群的可用范围是否满足要求 |
| `bot.stopped`、`resource.unavailable` | 机器人是否停用，所需酷应用是否已安装 |
| `invalidParameter.msgParam.invalid` | `msgParam` 是否为 JSON 字符串 |
| `send.too.fast`、`send.byToken.tooFast` 或限流响应 | 降低发送频率，按官方限流要求排队退避 |
| `ip.not.match` 或出口 IP 白名单错误 | 当前服务器真实出口 IP 是否满足开放平台配置 |
| @机器人后未收到回调 | 接收模式与客户端是否一致、连接是否存活、是否真正 @机器人、配置是否发布 |

## 8. 给员工发送私聊消息

同一应用机器人可向员工发送“人与机器人”的单聊消息，消息显示在员工与机器人的会话中。继续使用相同的 `robotCode`、应用凭据和“企业内机器人发送消息权限”，接收目标改为员工在本企业的钉钉 `userId`。

`userId` 必须作为字符串保存和传递，**保留开头的 0**；不能用姓名、手机号、`unionId` 或其他业务系统的数字主键代替。目标员工应由业务后端按任务指派、通知订阅和权限确定。

```http
POST https://api.dingtalk.com/v1.0/robot/oToMessages/batchSend
Content-Type: application/json
x-acs-dingtalk-access-token: <accessToken>

{
  "robotCode": "dingnkk0yssd8zyuwcif",
  "userIds": ["<员工在本企业的钉钉 userId>"],
  "msgKey": "sampleText",
  "msgParam": "{\"content\":\"【迈杰平台】钉钉私聊消息连通测试，请忽略。\"}"
}
```

一次最多传 20 个 `userId`；多人请求会分别向每个人发送私聊。仅给一个人发时，列表中放一个字符串即可。此接口不需要群 `openConversationId`。

成功响应除了 `processQueryKey`，还可能包含 `invalidStaffIdList`（无效用户）和 `flowControlledStaffIdList`（被限流用户）。**即使 HTTP 200 并返回回执，也必须检查这两个列表，按收件人分别记录状态**；批量任务不能只凭 HTTP 200 就把全部人员标为已受理，重试时也不能把已成功的人员再次整批发送。

本次指定员工的私聊实测结果：HTTP 200，两个失败列表均为空，返回 `processQueryKey`。测试内容为“【迈杰平台】钉钉私聊消息连通测试，请忽略。”，回执如下：

```text
tM3vONpZxibdY2fhjFfqYPWl4IzAmcsoeYVPhtNNuv0=
```

在第 5 节代码的同一模块中，可以补充以下单人发送函数，复用已有客户端和令牌缓存：

```python
def send_private_text(client, user_id, content):
    if not isinstance(user_id, str) or not user_id.strip() or not content.strip():
        raise ValueError("员工 userId 必须为非空字符串，消息不能为空")
    msg_param = json.dumps({"content": content}, ensure_ascii=False)
    if len(msg_param.encode("utf-8")) > 15000:
        raise ValueError("示例客户端限制 msgParam 不超过 15000 字节")
    token = client._access_token()
    body = client._post(
        "/v1.0/robot/oToMessages/batchSend",
        {
            "robotCode": client.robot_code,
            "userIds": [user_id],
            "msgKey": "sampleText",
            "msgParam": msg_param,
        },
        stage="send",
        headers={"x-acs-dingtalk-access-token": token},
    )
    if body.get("invalidStaffIdList"):
        raise DingTalkError("failed", "send", "invalid_recipient", 200)
    if body.get("flowControlledStaffIdList"):
        raise DingTalkError("failed", "send", "recipient_flow_controlled", 200)
    receipt = body.get("processQueryKey")
    if not receipt:
        raise DingTalkError("unknown", "send", "missing_process_query_key", 200)
    return receipt
```

由业务任务调用 `send_private_text(client, user_id, content)`。第 5 节命令行入口仍然发送群消息，接入私聊时应从业务代码显式调用此函数。

发送记录和去重沿用第 7 节，目标改为每位员工的 `userId`，并记录会话类型以区分群聊和私聊。该函数只发送一次；结果未知时先核实，不自动重发。

若返回 `chatbotId.notAllow.sendOTO`，检查机器人是否启用及主动单聊发送是否可用；若返回 `robot.oto.notExist`，检查员工与机器人的会话是否有效，必要时由员工打开机器人会话后重新联调。

## 9. 验证范围与官方参考

本次实测通过：现有应用凭据获取令牌、建立临时 Stream 连接、收到“渠道销售部”的 @消息回调、取得群 ID、通过应用机器人发送 `sampleText`、收到 HTTP 200 和 `processQueryKey`。验证未检查群成员已读状态；未验证客户端选群、其他群、其他应用凭据、酷应用消息、图片、卡片或批量消息。本文代码整理自已跑通的调用流程，正式接入仍需在目标应用环境联调。

另已验证：同一应用机器人向本次指定的一个员工 `userId` 发送私聊文本，HTTP 200，`invalidStaffIdList` 和 `flowControlledStaffIdList` 均为空，取得有效消息回执；未验证该员工已读状态或多收件人批量发送。

- [机器人发送群聊消息](https://open.dingtalk.com/document/orgapp/the-robot-sends-a-group-message)
- [批量发送人与机器人会话中机器人消息（支持单人私聊）](https://open.dingtalk.com/document/orgapp/chatbots-send-one-on-one-chat-messages-in-batches)
- [机器人接收消息](https://open.dingtalk.com/document/orgapp/robot-receive-message)
- [配置机器人](https://open.dingtalk.com/document/orgapp/configure-the-robot-application)
- [添加机器人入群](https://open.dingtalk.com/document/orgapp/add-robot-to-group)
- [获取群会话的 OpenConversationId](https://open.dingtalk.com/document/orgapp/obtain-group-openconversationid)
- [客户端选择会话](https://open.dingtalk.com/document/orgapp/jsapi-choose-chat)
- [官方 Python Stream SDK](https://github.com/open-dingtalk/dingtalk-stream-sdk-python)
- [打开普通页面：AppLink 的手机与电脑容器参数](https://open.dingtalk.com/document/orgapp/applink-open-normal-page)
- [消息链接说明：旧协议的 pc_slide 参数](https://open.dingtalk.com/document/orgapp/message-link-description)

后续开发入口：[平台工程与操作规范](../skills/mj-platform-standards/references/development.md)。


## 统一文字与图片发送

官方 [机器人发送消息类型](https://open.dingtalk.com/document/orgapp/types-of-messages-sent-by-robots) 定义了 `sampleMarkdown`（`title`、`text`）及 `sampleImageMsg`（`photoURL`）。要统一文字、图片和图文混排，可对群聊和私聊使用同一个 `sampleMarkdown` 消息规格；接收人及端点仍按本文前述方式选择。

```json
{
  "robotCode": "dingnkk0yssd8zyuwcif",
  "msgKey": "sampleMarkdown",
  "msgParam": "{\"title\": \"会议通知\", \"text\": \"会议改为下午三点。\\n\\n![](https://your-app.example.com/message-images/random-token)\"}",
  "userIds": [
    "01333608525827896521"
  ]
}
```

上例是私聊参数；群聊改用 `groupMessages/send` 并将 `userIds` 换为 `openConversationId`。图片 URL 需要为钉钉可访问的 HTTPS 地址，不应依赖平台登录 Cookie。不要把浏览器 `data:` 图片或上传素材接口的 `media_id` 直接放入 Markdown 图片位置；本次查阅的官方说明未明确保证 `media_id` 在该位置可用。

Auth 的机器人群发页面已采用模板共享的 `PlatformRichTextEditor`：前端提交 `contentHtml`，服务端转换 Markdown，验证并保存图片，生成每张图片独立的随机令牌链接。每条最多 6 张、图片合计 8 MB、单张 2000 万像素；支持 PNG/JPG/GIF/WebP。发送 HTML 不能直接当作钉钉消息参数；应保留文字/图片顺序并转换为该接口支持的 Markdown。已发送图片链接长期有效，持有链接即可访问，备份时需包含图片文件。

页面 API、历史格式、权限和重试规则见 [Auth 机器人群发说明](../apps/auth/ROBOT_MESSAGES.md)。平台内部应用统一使用 [机器人通知内部接口及 Python 封装](ROBOT_NOTIFICATIONS_INTERNAL_API.md)，由 Auth 集中持有钉钉凭据；其他应用不要导入 Auth 私有源码或直连其数据库。图文参数与转换已通过模拟接口测试；本次改造没有再向真实钉钉会话发送测试消息。
