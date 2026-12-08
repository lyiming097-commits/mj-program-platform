# 采购设置开发验收

## 范围

真实模式按账套加载采购基础资料、产品系列负责人、流程工期、财务规则、订单模板、到货/验收状态和供应商匹配规则。产品档案与 Auth 目录在设置页只读，应用权限设置仍是独立入口。

## 验收要点

- 选择具体账套后才读取配置；“全部账套”显示选择提示。
- 首次读取自动建立版本为 1 的默认快照；不同账套的快照互不覆盖。
- 应用管理员和 `manager` 可编辑、排序、停用、保存和模板导入/导出；其他岗位只读。
- 产品系列、产品和物料型号在设置页以只读目录展示；产品系列负责人规则只保存 Auth `userId`。
- 保存携带 `expectedVersion`，版本冲突返回 `SETTINGS_REVISION_CONFLICT`，草稿保留。
- 固定到货与验收状态只能改显示标签、排序和启停；服务端拒绝删除固定状态。
- 成功保存写入采购业务审计，包含变更分组及前后差异。

## 验证命令

```bash
npm --prefix apps/procurement-management/frontend run build
.local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py check
.local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test procurement_management_api.business_tests.test_settings
```

本地开发容器还验证了 `/settings/` 与 `/settings/procurement/` 的直达、刷新、账套配置读取、产品目录页签、应用权限设置入口，以及 1440×900、1024×768、390×844 三种尺寸无横向溢出。开发数据库已应用迁移 `0019–0021`；部署环境按标准启动流程应用迁移后再开放该接口。
