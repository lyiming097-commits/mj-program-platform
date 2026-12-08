# 方案附件

桌面标题区在「弱电接线图」后显示「方案申报书」「建设方案」两个入口，各自显示本类文件数量；手机标题区同样提供两个入口并允许换行。两个列表互不覆盖，旧的未分类附件默认在「方案申报书」中查看。支持普通方案、公司模板和个人模板的产品销售／项目销售。公司模板的六类附件由全部教室共用，未选择或没有教室时也可使用；普通方案和个人模板仍是项目销售按当前教室保存（唯一教室自动选择）、产品销售使用内部「未分组」，不增加可见教室或统计项。图纸仍仅在项目销售桌面显示，本次不增加手机或产品销售图纸入口。

附件弹窗支持多选上传 `.doc`、`.docx`（每份大于 0、不超过 30 MiB）、预览、原文件下载和确认移除。预览复用现有 PDF 阅读器，提供翻页和窗口适配。关闭预览回到原预览按钮，关闭列表回到标题入口。上传中阻止重复上传、切换教室、关闭弹窗和离开方案；只读用户只能预览、下载。转换失败保留文件，并提供重试和原文件下载。

## 接口与授权

以下路径均位于 `/api/maijie-mall`，`objects` 为 `solutions` 或 `solution-templates`：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/{objects}/{object_id}/word-attachments` | 返回支持的 `document_types` 及默认分类；沿用对象查看权限 |
| POST | `/{objects}/{object_id}/word-attachments` | multipart `file`、`_draft_revision` 和 `document_type`；返回不可变附件引用 |
| GET | `/{objects}/{object_id}/word-attachments/{file_id}` | 下载原文件 |
| GET | `/{objects}/{object_id}/word-attachments/{file_id}/preview` | 返回 PDF，首次读取按需转换 |

接口独立检查当前对象的可见范围、V0 私有性、个人模板归属和公司模板编辑权限。上传要求编辑权限、当前草稿 revision，待审核方案不能上传。读取要求附件已被当前对象的正式内容或本人草稿引用；上传者可在首次自动保存前读取自己在该对象上传的文件。复制引用时校验当前对象或原来源对象的访问权，不能通过猜测附件 ID 注入他人文件。

响应引用包含 `id`、`name`、`size`、`content_type` 和 `document_type`，不包含原始媒体 URL。`document_type` 为 `application`（方案申报书）或 `construction`（建设方案），上传未传时默认 `application`；其他值拒绝。分类保存在不可变文件元数据中，引用归一化时重新读取服务端分类，防止旧客户端遗漏字段或篡改引用导致串类。旧文件元数据缺少该字段时默认归入方案申报书，无需迁移数据库或批量改写原文件。服务器同时检查扩展名和 Word 文件结构，拒绝非 Word、伪装／损坏／加密文件、宏版 OpenXML 和超限压缩包；不信任客户端 MIME。原文件和 PDF 均通过上述接口读取，禁止从通用媒体路由绕过授权。上传、引用变化、预览和下载记录操作审计。

常见错误：`422 INVALID_WORD`、`422 ENCRYPTED_WORD`、`422 FILE_TOO_LARGE`、`409 WORKING_DRAFT_CONFLICT`、`503 WORD_PREVIEW_BUSY`、`503 WORD_PREVIEW_UNAVAILABLE`、`504 WORD_PREVIEW_TIMEOUT`。失败不清除本地引用或已上传的文件。

## 保存与运行依赖

普通方案工作草稿和个人模板 payload 使用 `roomWordAttachments: {教室名: [引用]}`；普通方案版本使用现有 `classroom_configs[教室名].word_attachments`。每个教室的数组同时保存两类文件的引用，前端按 `document_type` 分别呈现、合并更新；移除一类仅解除该类对应引用。产品销售固定使用内部 `未分组`。

公司模板及其草稿改用 `templateWordAttachments: [引用]` 和 `templateDesignDocuments: {rendering, topology, strong_current, weak_current}`，服务端以对象真实 `scope` 判断归属。详情额外返回 `attachment_scope: "template"`（公司）或 `"classroom"`（个人）；附件能力 GET 额外返回 `company_template_shared_attachments: true`。原 URL、上传格式、权限及草稿 revision 保持不变，无数据库字段、迁移或文件搬运。

旧公司模板缺少共享字段时，读取阶段归并全部旧教室附件，Word 按文件 ID、图纸在各类型内按 URL 去重，保留首次出现顺序；同名不同文件均保留。新字段存在即为权威，包括空数组／空对象；保存后只保留共享字段。省略附件字段的请求保留原值；已存共享字段不被旧客户端的教室映射覆盖，避免移除后复活。读取兼容不改写存储或草稿 revision。

公司模板的教室新增、复制、改名或删除不改变共享附件。从普通方案／个人模板生成公司模板时归并附件；复制公司模板保留共享附件；公司模板套用普通方案、复制为个人模板及单教室导入时，分别向目标教室复制引用，之后独立维护。来源文件不搬运，目标移除不影响来源。Excel 替换教室前先归并旧公司模板附件，避免因教室名称变化被过滤。

文件保存在本 App 媒体卷的 `solution-word-attachments/`：UUID 目录内保存原文件及元数据，`previews/` 保存转换缓存。移除只解除当前 JSON 引用，不删除文件，历史版本和其他教室仍可使用。备份和恢复需包含整个目录；当前没有自动清理策略。

商城后端镜像自行安装 `libreoffice-writer`、Noto 中文字体及 Carlito／Caladea 字体，Python 使用 `olefile` 校验旧版 Word。转换使用独立临时配置，禁用宏自动执行和链接自动更新；按内容 SHA-256 缓存，通过文件锁跨工作进程去重，最多并行 2 次，单次超时 60 秒。缓存键带 `writer-v1` 转换版本，升级转换规则时应更新该前缀。

## 隔离验证

```bash
python apps/maijie-mall/backend/manage.py test maijie_mall_api.test_solution_word_attachments maijie_mall_api.test_classroom_design_documents maijie_mall_api.test_solution_templates maijie_mall_api.test_solution_item_order maijie_mall_api.test_working_draft_concurrency
node --test apps/maijie-mall/frontend/src/utils/classroomTemplate.test.js
node apps/maijie-mall/frontend/scripts/solution-word-capabilities.browser.mjs
MALL_TEST_PYTHON=/path/to/app-python node apps/maijie-mall/frontend/scripts/solution-word-attachments.browser.mjs
MALL_WORD_SINGLE_CLASSROOM=1 MALL_TEST_PYTHON=/path/to/app-python node apps/maijie-mall/frontend/scripts/solution-word-attachments.browser.mjs
node apps/maijie-mall/frontend/scripts/classroom-design-documents.browser.mjs
node apps/maijie-mall/frontend/scripts/backdrop-browser-test.mjs
npm --prefix apps/maijie-mall/frontend run build
```

浏览器脚本启动本地隔离 SQLite 和真实商城 API，使用合成账号及自制 Word 样本，CRM／目录边界模拟，不连接生产。默认通过本地 Vite 代理发送浏览器原始 multipart 上传；用 `MALL_FRONTEND_ORIGIN` 检查其他前端时，因浏览器拦截无法转发文件句柄，仅对已知合成样本重新填充 multipart 内容。后端校验、授权、存储和转换均使用真实实现。支持 `PLAYWRIGHT_MODULE`、`CHROMIUM_PATH`、`MALL_TEST_OUTPUT`，宿主缺少 LibreOffice 时可用 `MALL_WORD_OFFICE_BINARY` 指向临时测试容器包装脚本（需要绑定转换工作目录并使用宿主 UID/GID）。生产使用镜像内置程序。

检查六种业务／对象组合、三种桌面尺寸和 `390×844`，输出截图、接口日志与结果 JSON。后端另检查加密／损坏／伪装文件、越权、历史引用、并发限额和超时回收。PostgreSQL 并发草稿测试在 SQLite 下跳过，不能将其报告为并发数据库验证通过。

统一前端预览继续连接正式 API。两个新入口打开时检查分类上传能力，旧版后端返回 405 时显示「附件分类上传待发布后启用」，保留已有文件的预览、下载和移除，避免把建设方案错误保存为申报书。能力请求失败可重试。完整分类上传与保存流程用隔离接口验收，确认后再正式发布前后端；正式发布需执行既有备份、健康检查和上线验证。

公司模板共享附件要求详情返回新归属标记。预览连接尚未支持该标记的后端时，公司模板整体只读，仍合并显示旧教室附件并允许预览／下载；个人模板与普通方案沿用现有编辑。完整新保存链路在隔离数据库／媒体环境验证后再发布。验收见 [公司模板共享附件](verification/company-template-attachments-2026-11-11/README.md)。

本次实际验证结果及截图见 [2026-11-09 验收记录](verification/solution-word-attachments-2026-11-09/README.md)。已另用隔离 PostgreSQL 17 执行全部 45 项相关测试，包括并发草稿测试，0 跳过。

2026-11-09 已正式发布前后端，含唯一教室直接打开的修正；最终镜像 54 项 PostgreSQL 回归、8 类打包页面场景及上线检查通过。[正式发布记录与截图](verification/word-attachments-release-2026-11-09/README.md)。

2026-11-10：方案附件拆分为方案申报书和建设方案；8 项前端测试、44 项 PostgreSQL 回归及多／单教室各 10 类浏览器场景通过。[本次验收记录与截图](verification/word-document-types-2026-11-10/README.md)。待统一预览验收后正式发布，本次不执行生产部署。

同日修正旧后端能力检查返回 405 时被通用拦截器额外弹出「请求方法不受支持」的问题：仅此能力请求将 405 交由弹窗处理，其他服务错误及登录恢复流程保持原处理。补充桌面／手机两种入口的专项浏览器检查，验证旧接口无红色误报、上传保持关闭，以及真实失败后可重试恢复上传。

2026-11-10 已正式发布两个分类入口及兼容提示修正；最终镜像 55 项 PostgreSQL 回归、10 类打包页面浏览器场景和上线检查通过。[本次正式发布记录与截图](verification/word-document-types-release-2026-11-10/README.md)。

2026-11-12：仅公司模板共享六类附件已正式发布，前后端均支持新归属契约，公司模板可按原权限编辑。60 项最终镜像 PostgreSQL 回归、11 项前端单元测试及 12 类桌面／手机浏览器场景通过；线上兼容投影、权限边界、静态资源和健康检查通过，无迁移。详见[正式发布记录与备份](verification/company-template-attachments-release-2026-11-12/README.md)。
