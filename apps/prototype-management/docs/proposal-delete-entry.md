# 提议详情删除入口修复

2026-11-27（北京时间），内部平台、校方与独立管理后台同步。仅前端调整，未发布生产。

## 原因与调整

预览内打开的提议详情已经使用完整弹窗，但仍传入 embedded 标记。两端 canDelete 原先直接排除此入口，导致服务端允许删除时按钮也不显示。内部端按钮还残留 hidden 样式类。

移除上述入口与隐藏样式限制，统一按服务端 allowed_actions 中的 delete 能力决定显示。按钮继续放在详情底部左侧；回收站、失效记录和无权限用户仍不提供入口。没有增加角色或放宽后端权限。原提交人或应用管理员必须仍有项目访问权，删除请求在服务端事务内重新校验。

沿用现有确认框、取消与 Esc、错误保留、软删除及审计逻辑。成功后关闭该提议详情，刷新预览提议列表、数量及角标；底层预览和未发送内容保持。删除不提供恢复入口，正文、附件和处理记录按现有策略保留。

## 交付状态

无尚未完成的开发项，无新增技术债务或临时妥协。潜在使用限制：非提交人的编辑人员或项目负责人本身不具有删除权，按钮仍会隐藏；身份名称不能代替实际应用管理权限。开发验收使用模拟业务接口，不代表已对真实生产记录执行删除。下一步建议优先在统一预览核对实际账号的权限，再按用户授权发布。

## 统一预览

- 内部端：https://oa.hzmaijie.com:4433/__preview/start?app=prototype-management
- 校方／独立后台：https://oa.hzmaijie.com:4433/__preview/start?app=prototype-proposal

## 针对性核验

两端类型检查、生产资源构建通过，产物仅输出 /tmp。模拟接口浏览器检查：独立端 1440×960、内部端 1024×768；验证无 delete 能力时不显示、有能力时底部左侧可见、取消与 Esc 不请求删除、确认框焦点归还、503 失败保留并重试、成功后列表数量和角标同步移除。底层预览节点与资源 URL 不变，未发送文字保留。两个场景均无页面异常、未适配请求或生产业务写入。

脚本及结果：/tmp/proposal-delete-entry-browser.mjs、/tmp/proposal-delete-entry-browser/results.json。按钮与结果截图在同目录；构建日志：/tmp/proposal-delete-entry-source-build.log、/tmp/proposal-delete-entry-internal-build.log；内部类型检查：/tmp/proposal-delete-entry-internal-typecheck.log。
