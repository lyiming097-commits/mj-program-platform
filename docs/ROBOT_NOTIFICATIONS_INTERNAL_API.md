# 内部应用机器人通知接口

内部应用的订单、审批、任务和定时提醒可统一通过 Auth 的机器人服务发送。应用后端使用自己已有的内部服务凭据，Auth 负责钉钉凭据、消息格式转换、图片存储、素材上传、发送队列、逐目标结果与发送历史。无须给业务应用分发钉钉应用 Secret。

接口提供 8 类消息发送、素材上传/查询、能力查询、结果查询和可用群聊查询；业务应用需要在自己的通知触发处接入。接口不会自动接管既有应用的通知。

多类型接口已于 **2026-10-20 13:40:24（北京时间）**部署到正式环境。鉴权、持久化幂等、全部模板参数、素材隔离及公网阻断已验证；上传和发送采用 mock，未发送真实钉钉消息，原生客户端渲染未实测。发布记录见 [机器人群发说明](../apps/auth/ROBOT_MESSAGES.md#2026-10-20-内部接口多类型消息发布)。

## 地址与认证

仅通过 Docker 内部网络调用，浏览器及公网不开放这些接口：

```text
http://auth-backend:8000/api/internal/robot-messages
```

每次请求必须提供：

```http
Content-Type: application/json
X-Internal-Service: crm-backend
X-Internal-Auth-Secret: <当前应用自己的内部服务 Secret>
X-Request-Id: <本次 HTTP 调用的追踪编号，可选>
```

凭据由 App 清单的 `auth.internalService` 登记，部署工具通过 Docker Secret 注入；与调用 Auth 组织接口使用同一套凭据。所有已登记且启用的内部服务均可调用通知接口，停用或移除的服务无法继续创建或查询通知，队列执行前也会重新校验服务归属及启用状态。

这套接口代表**应用系统通知**，可在没有人员登录的后台任务中使用。应用后端负责业务权限、接收人范围和通知触发条件；Auth 的人工群发人员权限继续用于管理页面。来源应用和服务由已验证凭据决定，客户端不能提交 `sourceAppId`、`sourceService`、`actorUserId`、`senderUserId` 或登录 `token`。管理员能在机器人发送历史中查看来源应用、业务编号和完整结果，普通人工发送者仍只看自己的记录。

## 发送通知

```http
POST /api/internal/robot-messages/send
```

```json
{
  "messageRequestId": "0c0ad601-c7c8-4488-a973-524b71f7f381",
  "businessKey": "order:123:approved",
  "content": "订单 123 已审批通过，请安排后续处理。",
  "groupIds": [1],
  "userIds": ["00123"]
}
```

| 字段 | 说明 |
| --- | --- |
| `messageRequestId` | 必填 UUID；一条业务通知一个编号，创建通知时保存，后续查询和重试始终复用 |
| `businessKey` | 可选，最多 200 字，不含控制字符；用于关联业务记录，不是防重复键 |
| `content` | 普通文字；服务端自动转为统一图文格式，HTML 字符按文字处理 |
| `contentHtml` | 富文本；支持文字、图片和混排 |
| `message` | 下述结构化消息对象；`message`、`content`、`contentHtml` 必须且只能提供一个 |
| `groupIds` | 登记群的数字 ID 列表，从下述群查询接口取得；不是群名或 `openConversationId` |
| `userIds` | 本企业钉钉员工 ID 字符串列表，保留前导零；可复用现有 Auth 员工搜索接口 |

可以混选群和人，合计 1–100 个目标。群必须已登记、启用且属于当前机器人；人员必须为启用部门中的在职、启用钉钉员工。发送时会再次检查对象是否有效。

图文示例：

```json
{
  "messageRequestId": "7370cfda-80c4-4e1c-9611-2f9ff93ab3b5",
  "businessKey": "report:2026-10-20:daily",
  "contentHtml": "<p>今日报表已生成。</p><p><img src=\"data:image/png;base64,...\"></p>",
  "userIds": ["00123"]
}
```

示例中的 `...` 必须替换为真实图片的 Base64。图片支持 PNG/JPG/GIF/WebP，每条最多 6 张，合计 8 MB，单张不超过 2000 万像素；请求体最大 12 MB。服务端不下载任意外部图片，不接受 SVG。序列化后钉钉 Markdown 参数不超过 15,000 字节；超限会拒绝，不截断。兼容字段 `content` 和 `contentHtml` 继续使用 `sampleMarkdown`，每个接收对象收到一条消息。

### 网页链接在钉钉内打开

兼容字段 `content` 中的完整 HTTP(S) 网址、`contentHtml` 中的网页超链接，以及结构化消息的富文本正文、链接卡片网址和操作卡片按钮，传普通 `https://...` 地址即可，发送时会转换为钉钉 AppLink。例如：

```text
https://applink.dingtalk.com/page/link?url=<完整网址进行 URL 编码>&target=fullScreen&targetDesktop=workbench
```

`target=fullScreen` 指定手机钉钉全屏容器；`targetDesktop=workbench` 指定电脑钉钉工作台，桌面端优先使用此参数。官方最低版本：Android / iOS 6.5.45，macOS / Windows 7.0.40。参见 [钉钉官方：打开普通页面](https://open.dingtalk.com/document/orgapp/applink-open-normal-page)。

正文中的图片地址仍作为图片显示；代码片段、邮件和电话链接保持原用途。已有 AppLink 网页链接直接更新打开参数，其他 AppLink 原生功能链接保持原用途。历史详情保存原网页链接；旧消息不会追溯修改。浏览器内置打开不等于免登录，也不绕过目标应用权限；用户主动选择“外部浏览器打开”、复制网址或目标网站主动跳出时，不能强制拦截。

结构化 `message.type=text` 的文字及 Markdown/操作卡片的原生 `text` 正文保持调用方语法，不自动改写其中的链接。需要在钉钉内打开时，使用 SDK 的 `client.link(url)` 构造网址再放进正文，或改用 `contentHtml`。

以上为服务端生成规则及官方支持范围。`workbench` 表示工作台打开，不承诺复用现有浏览器窗口或新增浏览器标签页；真实设备的打开效果需要在相应版本钉钉上验证。

### 返回结果

首次创建返回 **202**，同一通知的相同请求再次提交返回 **200**。两者都只表示平台已记录，不能据此判断钉钉已受理：

```json
{
  "ok": true,
  "requestId": "http-trace-id",
  "messageRequestId": "0c0ad601-c7c8-4488-a973-524b71f7f381",
  "id": 123,
  "sourceKind": "application",
  "sourceAppId": "crm",
  "sourceService": "crm-backend",
  "businessKey": "order:123:approved",
  "status": "sending",
  "recipients": [
    {
      "id": 456,
      "kind": "person",
      "userId": "00123",
      "targetName": "接收人姓名快照",
      "groupId": null,
      "status": "pending",
      "message": "",
      "errorCode": "",
      "processQueryKey": ""
    }
  ]
}
```

实际响应还包含 `createdAt`、`senderName`、`content`、`contentHtml`、`messageType`、`message`、`images` 等。`messageType` 是钉钉模板 Key；`message` 是结构化内容快照（兼容旧消息为 `{}`），Base64 图片替换为持久链接，素材只返回平台 UUID，不暴露钉钉原始素材编号。`requestId` / `X-Request-Id` 是每次 HTTP 的追踪编号；**`messageRequestId` 才是持久的通知编号**。修改消息类型、正文、卡片按钮、素材、目标或业务编号后不能复用同一个通知编号，否则返回 `409 REQUEST_CONFLICT`。编号全平台唯一；建议应用保存随机 UUID，或使用包含 App ID、业务事件和版本的 UUIDv5。

## 结构化消息类型

人工发送页面继续使用富文本编辑区发送文字和图片。下面的类型仅供内部应用后端调用；所有类型共用群/人员混选、幂等、逐目标结果和发送历史。

请求外层与前文一致，把 `content` / `contentHtml` 替换为 `message`：

```json
{
  "messageRequestId": "1d0b62b9-8215-4c18-aeb7-c333b5f542ce",
  "businessKey": "order:123:ready",
  "userIds": ["00123"],
  "message": {
    "type": "actionCard",
    "title": "订单待处理",
    "text": "**订单 123** 已进入待处理阶段。",
    "buttons": [{"title": "查看订单", "url": "https://oa.hzmaijie.com:4433/?app=crm"}]
  }
}
```

| `type` | 必填字段（均在 `message` 内） | 钉钉模板 |
| --- | --- | --- |
| `text` | `text`：原生文字 | `sampleText` |
| `markdown` | `title`；`text` 或 `contentHtml` 二选一 | `sampleMarkdown` |
| `image` | `url`：可直接读取的 HTTPS 图片，或受支持的 `data:image/...;base64,...` | `sampleImageMsg` |
| `link` | `title`、`text`（摘要）、`url`；`imageUrl`（HTTPS 图片）或 `imageMediaId`（上传图片 UUID）二选一 | `sampleLink` |
| `actionCard` | `title`；`text` 或 `contentHtml` 二选一；`buttons`：按钮数组 | 见下表 |
| `file` | `mediaId`：上传文件 UUID；名称和扩展名取上传记录 | `sampleFile` |
| `audio` | `mediaId`：上传语音 UUID；`durationMs`：时长，正整数，单位毫秒 | `sampleAudio` |
| `video` | `mediaId`：上传视频 UUID；`coverMediaId`：上传封面图片 UUID；`durationSeconds`：时长，正整数，单位秒 | `sampleVideo` |

类型区分大小写，不接受该类型之外的字段。`title` 最多 200 字，按钮标题最多 64 字，网址最多 4096 字；标题及按钮标题不能含控制字符。钉钉最终消息参数总计不超过 15,000 字节，中文按 UTF-8 字节计算，不截断。视频可同时提供 `width` 和 `height`，均为 1–16384 的整数像素；两者必须一起提供。时长由调用方提供，服务端不转码、不推断音视频时长。

操作卡片每个按钮固定为 `{"title":"查看详情","url":"https://..."}`，网址必须是完整 HTTP(S) 地址。`layout` 默认为 `vertical`：

| `layout` | 按钮数量 | 钉钉模板 |
| --- | --- | --- |
| `vertical` | 1 | `sampleActionCard` |
| `vertical` | 2 / 3 / 4 / 5 | `sampleActionCard2` / `3` / `4` / `5` |
| `horizontal` | 恰好 2 | `sampleActionCard6` |

这是打开业务页面的按钮卡片。按钮本身不执行审批等业务动作；如需审批，进入业务页面后完成权限校验和操作。这套普通机器人模板接口不包含交互卡片回调或卡片动态更新。

以下为可以传给 `client.send(message=..., ...)` 的各类内容示例。素材 UUID 使用下一节上传结果中的 `id`：

```python
# 原生文字、Markdown、单图。
message = {"type": "text", "text": "订单已处理"}
message = {"type": "markdown", "title": "日报", "text": "## 今日进展\n- 已完成 3 单"}
message = {"type": "image", "url": "https://example.com/public/report.png"}

# 也可以让服务端把富文本转换为 Markdown，网页链接会转换为 workbench AppLink。
message = {"type": "markdown", "title": "日报", "contentHtml": "<p><strong>今日进展</strong></p>"}

# 原生 Markdown 正文需要内置打开时，显式构造链接。
url = client.link("https://oa.hzmaijie.com:4433/?app=crm")
message = {"type": "markdown", "title": "通知", "text": f"[查看详情]({url})"}

message = {"type": "link", "title": "报表已生成", "text": "点击查看最新报表",
           "url": "https://example.com/reports/123", "imageMediaId": cover["id"]}
message = {"type": "actionCard", "title": "订单通知", "text": "**订单 123** 待处理",
           "layout": "horizontal", "buttons": [
               {"title": "查看订单", "url": "https://example.com/orders/123"},
               {"title": "查看客户", "url": "https://example.com/customers/456"}]}
message = {"type": "file", "mediaId": attachment["id"]}
message = {"type": "audio", "mediaId": audio["id"], "durationMs": 3500}
message = {"type": "video", "mediaId": video["id"], "coverMediaId": cover["id"],
           "durationSeconds": 30, "width": 1920, "height": 1080}
```

原生 Markdown 按钉钉支持的语法渲染，不等于任意 HTML/CSS。历史详情以安全文字/链接或原有富文本预览记录内容；附件保留文件名和类型摘要，不在历史页播放音视频或复刻钉钉卡片。官方格式参见 [企业机器人消息类型](https://open.dingtalk.com/document/orgapp/types-of-messages-sent-by-robots)。

## 素材上传与查询

文件、语音、视频和视频封面先上传到钉钉，再引用平台返回的 UUID。链接卡片封面也可复用已上传图片。所有操作使用相同的内部服务凭据：

```http
POST /api/internal/robot-messages/media/upload
```

```json
{"kind":"file","fileName":"订单.pdf","contentBase64":"<文件字节的标准 Base64，无 data: 前缀>"}
```

成功返回 **201**：

```json
{"ok":true,"requestId":"http-trace-id","id":"f370cce6-859e-4ee4-b794-1aeabcf5827b","kind":"file","fileName":"订单.pdf","byteSize":12345,"createdAt":"2026-10-20T06:00:00+00:00"}
```

`id` 是平台素材 UUID，不是钉钉 `media_id`。不能直接传入外部获取的钉钉素材 ID；平台只允许当前应用、当前服务、当前机器人的素材，发送执行前再次校验。素材查询使用 `POST /media/get`，请求 `{"mediaId":"<上传返回的 id>"}`，返回同一元数据；不属于当前应用服务或机器人的素材返回 404。

| `kind` | 单文件最大体积 | 允许扩展名 |
| --- | --- | --- |
| `image` | 20 MiB；不超过 2000 万像素 | jpg / jpeg / png / gif / bmp |
| `file` | 20 MiB | xlsx / pdf / zip / rar / doc / docx |
| `audio` | 2 MiB | amr |
| `video` | 20 MiB | mp4 |

上传请求体最大 28 MiB；文件名最多 255 字且不含目录，校验扩展名、文件头和图片格式。语音上传官方支持 AMR/MP3/WAV，而机器人语音消息官方列为 OGG/AMR；本接口使用两者交集 AMR，不能把 MP3 改扩展名后发送。图文正文内的 Base64 图片仍沿用原来的 PNG/JPG/GIF/WebP、每条最多 6 张和合计 8 MiB 限制，与上述钉钉素材上传是不同用途。

素材上传同步调用钉钉，只上传素材，不产生通知或发送历史。失败不会保存有效素材记录，超时可重新上传；共享 SDK 不自动重试。Auth 仅保存素材元数据和钉钉引用，不持久保存这类音视频/附件的原始文件。素材在钉钉端的可用性以钉钉实际结果为准，查询只确认本地元数据，不能证明素材仍可用；不承诺永久有效。建议临近发送时上传，原始文件由业务应用按自身附件规则保存，明确失效后重新上传并按通知结果决定是否创建新消息。

Python 流程：

```python
from pathlib import Path
from platform_auth.robot_messages import RobotMessageClient

client = RobotMessageClient()
attachment = client.upload_media(kind="file", file_name="订单.pdf", data=Path("订单.pdf").read_bytes())
metadata = client.media(attachment["id"])
result = client.send(
    message_request_id="c43aa1d4-4c8b-4297-bc54-fe6429f1dc92",  # 业务侧已保存的通知 UUID
    message={"type": "file", "mediaId": attachment["id"]},
    user_ids=["00123"], business_key="order:123:attachment",
)
```

媒体接口错误包括 `INVALID_ROBOT_MEDIA`、`ROBOT_MEDIA_NOT_FOUND`、`ROBOT_MEDIA_UPLOAD_FAILED`、`ROBOT_MEDIA_OWNER_CHANGED`；响应不包含上游凭据、原始错误或钉钉素材编号。官方依据：[上传媒体文件](https://open.dingtalk.com/document/orgapp/upload-media-files)。

## 查询接口能力

`POST /api/internal/robot-messages/capabilities`，请求 `{}`；SDK 为 `client.capabilities()`。返回 `messageTypes`、`messageParameterMaxBytes`、操作卡片按钮规格、各类素材的 `maxBytes` / `extensions`、`desktopLinkTarget` 和旧内容字段兼容标识。这个接口说明平台支持范围；实际发送仍取决于钉钉机器人权限及接收对象。

## 查询发送结果

```http
POST /api/internal/robot-messages/requests/get
```

```json
{"messageRequestId":"0c0ad601-c7c8-4488-a973-524b71f7f381"}
```

返回同一结构及当前逐目标结果。只有原应用的原服务能够读取；其他应用、同应用的另一服务、人工发送记录和不存在的编号均返回 404。

| 状态 | 调用方处理 |
| --- | --- |
| `pending` / `sending` | 排队或发送中，继续查询。批次汇总状态为 `sending` |
| `accepted` | 钉钉已受理，不等于用户已读 |
| `failed` | 明确失败，查看每个目标的错误；处理原因后按新的业务通知重发 |
| `partial` | 部分成功、部分失败；只针对需要重发的失败目标创建新通知 |
| `unknown` | 结果不明确，可能已发出；人工核实，禁止自动新建编号重发 |

调用超时、连接中断、409 或 5xx 时，先用原编号查询。查询返回 404 后，可以用**相同编号、相同正文及相同目标**重新提交；即使原请求稍后提交完成，数据库幂等检查仍会阻止再次入队。查到记录后按结果处理，不要另发一遍。

Auth 对外钉钉 POST 不自动重试，重复队列任务不会重复认领已发送或不确定的目标。超过一小时仍排队的目标会失败；已认领超过三分钟但无结果的目标转为 `unknown`。消息使用独立的 `auth_robot_messages` 队列和 `auth-robot-worker`（2 并发），通讯录同步继续使用 `auth_sync` 和 `auth-sync-worker`。消息不会排在通讯录同步任务后面；网络耗时、消息量和钉钉限流仍会影响受理时间，不提供严格即时送达保证。

## 查询可用群聊

```http
POST /api/internal/robot-messages/groups/query
```

```json
{"keyword":"渠道","limit":100,"offset":0}
```

返回 `items: [{id, name}]`、`total`、`limit`、`offset`、`configured`、`maxTargets`、`maxImages` 和 `maxImageBytes`。默认 100 条，最大 100 条；没有关键词时列举当前机器人的全部启用登记群，需要时继续分页。

该接口不登记新群。新增群仍由后台管理员在机器人群发页面登记，且须先把机器人加入目标钉钉群。员工目录使用既有 `POST /api/internal/org/users/search`。

## Python 调用封装

共享模块在 `packages/platform-backend/platform_auth/robot_messages.py`。使用共享 `platform_auth` 的业务 App 在更新镜像后即可导入；不引用 Auth 应用的私有源码。

```python
from platform_auth.robot_messages import RobotMessageClient, RobotMessageError

client = RobotMessageClient()

# 从已经持久化的业务通知中读取，不要在重试循环里重新生成 UUID。
message_id = "0c0ad601-c7c8-4488-a973-524b71f7f381"
try:
    result = client.send(
        message_request_id=message_id,
        content="订单 123 已审批通过，请安排后续处理。",
        user_ids=["00123"],
        business_key="order:123:approved",
    )
except RobotMessageError as error:
    # 保存 error.code 和 message_id；uncertain=True 时先核对原请求。
    # 连接失败时 get() 也可能失败，应由业务任务稍后继续核对。
    if error.uncertain:
        result = client.get(message_id)
    else:
        raise

# 排队中记录稍后查询；返回 accepted 才能标记“钉钉已受理”。
result = client.get(message_id)
```

`client.send(content_html="<p>...</p>", ...)` 用于富文本；`client.send(message={...}, ...)` 用于结构化类型；`client.groups(keyword="渠道", limit=100, offset=0)` 用于群查询。封装不自动重试、不替调用方生成通知编号、不跟随 HTTP 重定向；请求结果不明确时抛出 `RobotMessageError`，携带 `code`、`status_code`、`message_request_id`、`uncertain`。

配置复用 `SERVICE_NAME` 和 `AUTH_SERVICE_INTROSPECTION_SECRET_FILE`，也兼容由容器启动器加载的 `AUTH_SERVICE_INTROSPECTION_SECRET`。默认服务地址从 `AUTH_INTROSPECTION_URL` 的主机派生，可选 `AUTH_ROBOT_MESSAGES_URL` 指定完整内部前缀；默认超时 30 秒。Secret 只在后端读取，不能放进前端。

## 业务接入顺序

1. 业务事务内先保存通知记录，包含唯一业务事件键、通知 UUID、接收人及内容快照。业务事务回滚时，不应发出通知。
2. 事务提交后由业务任务发送；保存平台结果。应用自身的业务权限、接收人范围及通知开关在此之前完成校验。
3. 排队中或提交结果不明确时查询原编号，避免前端重复点击、任务重跑导致重复通知。
4. 管理员在 Auth 的发送历史中按应用名称筛选，详情查看业务编号、图文和每个目标的结果。

不提供通用的通知定时规则、业务模板、撤回、已读状态或失败自动重发；这些按业务应用的实际需要实现。

图片保存于 Auth media 卷，发送链接使用独立随机访问令牌；持有链接即可读取，长期有效，便于已发送消息继续展示。部署和备份规则、人工发送功能见 [机器人群发说明](../apps/auth/ROBOT_MESSAGES.md)，钉钉侧配置见 [钉钉接入指南](DINGTALK_GROUP_MESSAGING.md)。
