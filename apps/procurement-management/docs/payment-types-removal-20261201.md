# 移除分期付款（2026-12-01）

本次已随采购版本 `all-pending-20261201-090004` 正式上线。[正式发布记录](deployment-all-pending-20261201-090004.md)

## 行为

- 采购、委外付款申请仅提供“应付货款”和“预付货款”；删除分期类型、定金／尾款选择及其专用创建逻辑。辅费、独立款项和垫付报销沿用各自适用类型。
- 单笔创建、草稿保存／提交、分组预览及批量提交均拒绝 `scenario=staged` 或非空 `installment`；批量混入分期请求时整批失败。
- 旧分期草稿恢复及退回重提时清空付款类型，提示重新选择应付或预付；不会自动改写原业务含义。保留旧草稿内容，选择有效类型后按原校验保存。
- 已有分期申请、审批、实际付款及审计不删除，仍保留原有发票和尾款凭据保护。数据库中的历史枚举、阶段字段及历史展示／快照代码因此保留。
- 清理旧 Vue 节点表单、网关和退役原型模块的分期创建分支，避免备用入口恢复该功能。普通付款的分次实际付款能力保持。
- 回归同时修复恢复草稿后连续保存复用操作 ID 的问题：操作签名包含当前草稿版本，新的版本写入使用新操作 ID，失败重试仍沿用相同版本的操作 ID。

## 验证

| 项目 | 结果 |
| --- | --- |
| 隔离 PostgreSQL 结算 V3 回归 | 62 项通过；覆盖各创建端点拒绝、旧草稿、混合批量不写入、历史记录读取及审批 |
| 前端付款／结算相关单元 | 12 项通过 |
| 测试时工作树全量前端单元 | 449 项中 446 通过、3 失败，均涉及其他会话新增商务集成控件／设置计数；本任务未修改这些控件或测试 |
| 最终构建产物浏览器 | 4 项通过，27 项按名称跳过；覆盖采购／委外类型、768／1024／1440px、旧草稿重选保存、总账套保持、草稿附件重试、主管及财务链路、预览失效保护 |
| Django 检查／迁移一致性 | 通过；`No changes detected` |
| 显式正式配置隔离构建 | 通过；仅现有大分块提示 |
| 统一预览 | 服务健康；实际模块含两个有效选项及旧草稿提示；匿名访问返回 401 |

浏览器的旧分期草稿仅在测试环境改写 GET 响应，所有保存、审批和财务写入走隔离数据库的真实 API；后端测试直接建立历史草稿验证服务端保护。未使用正式业务写入测试，未绕过正式登录或业务权限。

首次浏览器运行遇到本机 Chromium 路径差异；指定现有浏览器后继续。回归补齐了原测试遗漏的必填摘要，并修正旧草稿测试对带查询参数详情 URL 的匹配；修复草稿操作 ID 后最终四项全部通过。

证据：[汇总](evidence/payment-types-removal-20261201/verification.json)、[浏览器](evidence/payment-types-removal-20261201/browser-final.log)、[相关单元](evidence/payment-types-removal-20261201/unit-related.log)、[全量单元及三项失败](evidence/payment-types-removal-20261201/unit-final.log)、[构建](evidence/payment-types-removal-20261201/build-final.log)、[预览核验](evidence/payment-types-removal-20261201/preview-verification.json)。三宽确认页：[768px](evidence/payment-types-removal-20261201/payment-types-768.png)、[1024px](evidence/payment-types-removal-20261201/payment-types-1024.png)、[1440px](evidence/payment-types-removal-20261201/payment-types-1440.png)。

构建使用：

```sh
python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker \
  --source-root .runtime/procurement-payment-types-20261201/source
```

## 交付状态

正式后端已启用旧分期请求的校验。发布候选 449 项前端单元测试全部通过，覆盖上表记录的三项商务集成测试。[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)
