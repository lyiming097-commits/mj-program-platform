# 开发管理单文件离线版

## 运行与数据范围

交付文件为 `apps/dev-management/exports/开发管理-离线演示.html`，直接使用桌面 Chrome／Edge 打开。组件、异步页面、依赖、样式、业务记录和已打包文件均内嵌，无需服务器、登录或联网。复用最新真实前端，包含需求分组、项目、排期、任务、资料管理、统一主干与权限弹窗、产品树维护、周报、项目留言、统计、模板、人员、设置、审计及优化建议。

本版包含全量真实业务快照，不抽样、不脱敏、不加入虚构人员或示例业务。真实姓名、部门、联系方式、业务编号、描述、内嵌图片和关联信息保留。活动列表排除已删除对象；停用内容按现行页面入口查看，历史记录与审计保留在快照中。原本没有历史记录的模块展示空状态，可以在离线文件中现场新增。

离线资源范围如下。

- 产品档案封面使用线上相同的真实缩略图和预览图规格，全部嵌入；自定义产品封面同样嵌入。
- 需求、任务、成果、周报、建议和资料管理的历史业务附件只保留文件名、类型、大小、上传人、日期及关联。
- 历史附件预览或下载会显示“原附件未包含在离线文件中”。ZIP 涉及缺失内容时列出缺失项并终止。
- 本地新上传文件可正常预览、下载和保存。单文件上传校验为 500 MB，封面 30 MB，建议视频 20 MB。
- 已有富文本内嵌图片保留。远程图片的原始业务地址保留，离线渲染不访问网络；外部网站和其他独立应用提供离线说明。

## 生成命令

仓库根目录执行，要求已安装前端锁定依赖、Node.js 20+、Python 3：

```bash
python3 apps/dev-management/scripts/build_offline_demo.py
```

默认复用已提取的真实 `frontend/offline/seed.json` 与 `assets.ndjson`，不连接数据库。生成最终 HTML 及 `exports/build-manifest.json`。独立 Vite 入口禁用环境文件读取，不读取生产 Secret，不改变在线入口或生产构建目录。

重新提取完整数据并构建：

```bash
python3 apps/dev-management/scripts/build_offline_demo.py --refresh-data
```

提取使用现有容器中的正式模型、序列化和组织／产品目录读取能力；开发管理数据库使用 `REPEATABLE READ, READ ONLY` 一致性事务，记录所有模型的提取数量和 PostgreSQL 快照。组织、产品档案封面及优化建议各自记录来源版本或读取快照与提取时间；跨服务不宣称同一全局事务。完整查询失败、记录数不符、封面不完整或文件大小不匹配时终止，不静默省略。原始文件存储只读，封面按正式图片规格读取或在内存生成，不写入生产缓存。

可使用 `--output-dir <目录>` 生成独立候选文件。`--container`、`--feedback-container` 用于指定相应只读服务容器。构建清单记录业务／历史表数量、来源版本、提取时间、资源清单、源码指纹、输出字节数及 SHA-256。构建逐个核对嵌入资源的字节数与 SHA-256，缺失、重复及超限资源均拒绝打包。此命令不部署、不迁移数据库、不修改生产记录或权限名单。

## 离线实现

| 模块 | 职责 |
| --- | --- |
| `build.mjs`、`main.js` | 独立构建、真实组件复用、资源内嵌。身份选择器插槽、导航、图片和附件适配均在离线构建中接入 |
| `prepare-seed.mjs` | 真实快照的结构转换、关联初始化及安全的本地新增 ID，不生成授权或示例记录 |
| `routes.js`、`api.js` | 按方法登记前端接口契约，本地事务、失败回滚、修订校验、文件上传及审计；未知接口明确返回 501 |
| `requirements.js`、`projects.js`、`template-sync.js` | 需求、项目、节点、任务、成果、关联及模板同步 |
| `versions.js`、`definitions.js`、`materials.js` | 版本核验、动态默认项、独立授权、根目录文件、目录上传、重名处理及批量文件操作 |
| `discussions.js`、`feedback.js` | 项目／产品留言、周报、建议讨论、关注及本地关联任务 |
| `identity.js`、`attachments-access.js`、`audit-access.js` | 真实角色、主干／资料夹名单、共享附件与审计的授权判断 |
| `store.js`、`zip64.js` | 包 ID 隔离、IndexedDB 增量保存、查询索引、分块文件读取及 ZIP64 |
| `navigation.js`、`OfflineRoot.vue` | hash 路径、左侧栏底部的真实人员切换、前进后退及草稿／提交／上传保护 |

左侧栏底部的身份下拉框列出真实有效人员。初始选择组织顺序中的首位有效 App 总管理，其次统一权限管理员，再其次首位有效人员。真实组织中已有的平台系统管理员标记保留，不给其他人员额外赋予系统身份。App 管理身份和权限管理身份不自动获得受管内容读写权限；读取按真实读取／写入名单并集，停用项只读。切换身份重建页面并清空内部剪贴板，写入仅影响本地数据。身份权限作用于离线界面与接口，持有 HTML 的人员可直接读取其中的原始快照。

IndexedDB 按演示包 ID 隔离，保存对 HTML 初始记录的修改、新增文件和删除标记。查询索引用于任务、项目及相关记录。保存失败或空间不足时提示当前修改仅在本次打开期间有效。复制 HTML 到另一浏览器时，从文件中的初始快照打开。

封面以独立 Base64 资源写入 HTML，显示时转为 Blob。目录及多项下载使用分块计算 CRC 的无压缩 ZIP64，保留中文路径及空目录。浏览器内存、磁盘和配额决定实际可处理的总大小。

## 验证

```bash
node apps/dev-management/frontend/offline/full-contracts.mjs
node apps/dev-management/frontend/offline/full-extended.mjs
node apps/dev-management/frontend/offline/full-verification.mjs
node apps/dev-management/frontend/offline/full-ui.mjs
node apps/dev-management/frontend/offline/verify-artifact.mjs
node apps/dev-management/scripts/report_offline_demo.mjs
```

浏览器验证使用全新 Chromium 上下文、`offline: true` 和实际 `file://` 文件，记录页面异常、联网尝试及接口调用。所有测试写入仅发生在隔离浏览器本地，不访问生产 API。结果、截图、确切大小和覆盖边界见 `exports/verification/验证记录.md`；接口登记区分实际执行成功与尚未执行的组合，不把页面遍历等同于穷尽全部交互。

## 浏览器边界

目标为现代桌面 Chrome／Edge；自动化使用 Chromium，不替代品牌浏览器逐项人工复核。桌面最小画布 1024px，窄窗口横向浏览。初次打开需解析全量记录及封面，首次耗时见验证记录。浏览器隐私模式、受管策略、`file://` 存储隔离和配额可能限制本地持久保存。同一包的多个标签页不提供实时协作合并。
