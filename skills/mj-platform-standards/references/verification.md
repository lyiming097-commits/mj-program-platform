# 验证规范

按变更风险选检查，避免每次小文字修改跑全平台测试。不能只看 build 成功就宣布交互完全一致。

| 变更 | 验证 |
| --- | --- |
| 模板前端 | frontend build；`node --test apps/starter-app/frontend/tests/standards.browser.test.mjs` |
| 模板/脚手架 | `python3 -m unittest platform_runtime.tests.test_scaffold platform_runtime.tests.test_new_app`；需要生成前端构建时置 `MJ_RUN_SCAFFOLD_FRONTEND_BUILD=1` |
| 权限语义/API | 对应 App 后端授权、代理、版本冲突测试；不使用真实账号改生产权限 |
| 自制遮罩 | `node scripts/check-backdrop-dismiss.cjs`；共享基础回归 `node --test packages/platform-ui/tests/backdrop-dismiss.browser.test.mjs` |
| 共享浮层/遮罩行为 | 再按 `ai写代码前必读/README.md` 跑 CRM/其他 App/商城代表浏览器回归 |
| manifest/平台入口 | `python3 scripts/appctl.py check --skip-secrets`，说明 Secret 未在此检查 |
| skill | skill-creator 的 `quick_validate.py`；确认引用文件存在，安装目录指向唯一版本化源 |

浏览器测试用 mock API 和隔离上下文。模板至少检查 1440×960、1024×768、390×844：外壳尺寸、页面无横向溢出、权限三段信息、添加/排除/恢复、双版本保存及 409、选择弹窗焦点/连续勾选/完整遮罩点击、菜单边缘定位/键盘/清空/多选、草稿离开取消和放弃。抽屉/宽表测试覆盖跨界拖动不关闭和拖拽后不误打开记录。

若自动化依赖缺失或某项没跑，说明具体缺项；不把静态审查说成全量浏览器验收。截图用于人工核对视觉，并报告保存位置。记录仅模板/新脚手架已对齐，不能声称本次已迁移全部旧系统。
