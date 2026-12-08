# 方案教室清单分级

项目销售的普通方案和公司／个人方案模板使用同一套清单分级：

| 一级分类 | 二级分类 |
| --- | --- |
| 一、通用设备 | 1.1 显示设备；1.2 集控设备；1.3 扩声设备；1.4 录播设备；1.5 网络设备 |
| 二、专用设备 | 2.1 班牌设备；2.2 门禁设备；2.3 标考设备 |
| 三、系统集成 | 无 |
| 四、家具 | 无 |
| 五、环境建设 | 无 |

前端 `src/utils/classroomCategories.js` 和后端 `maijie_mall_api/classroom_categories.py` 同步维护。前端表格、添加产品与拖动目标使用此结构；Excel 下载模板、导入和导出使用相同分级。产品销售平铺列表和手机页面布局保持原有形式。

## 历史兼容

- 保留原 `equipment` 键，更名为“通用设备”；原讲台集控、扩声系统、录播系统只调整显示名称及编号。
- 原标考系统归入“专用设备／标考设备”。原合并的“专用设备（班牌、门禁等）”按产品名称及档案路径识别为班牌或门禁，无法识别时归入“专用设备／未分类”。
- 原“电脑设备”移至“通用设备／未分类”，产品仍完整保留。
- 原装修、环境设备统一显示为“环境建设”。已有自定义大类和子类继续保留，内置分级始终补齐。
- 读取时兼容旧快照，不批量回写历史版本或修改商品档案分类。商品价格、数量、手工顺序及选配组件关系保持不变；后续正常草稿、模板和版本保存仍使用原接口及冲突保护。
- 含子类的大类下有直接产品时，Excel 导出添加 `1.0／2.0 未分类` 标题以支持回导。教室汇总原“设备金额”包含通用设备和专用设备，不改变汇总表字段。

## 验证

使用隔离浏览器模拟全部业务 API，后端使用无网络容器与内存 SQLite，不操作正式业务数据：

```bash
node --test apps/maijie-mall/frontend/src/utils/classroomCategories.test.js apps/maijie-mall/frontend/src/utils/solutionItemSorting.test.js
node apps/maijie-mall/frontend/scripts/solution-reorder.browser.mjs
python apps/maijie-mall/backend/manage.py test maijie_mall_api.test_classroom_categories maijie_mall_api.test_solution_import maijie_mall_api.test_solution_item_order
npm --prefix apps/maijie-mall/frontend run build
```

统一前端预览只切换前端源码，连接的 API 仍是正式版本。Excel 新分级在后端正式发布后生效，验收阶段使用隔离接口验证；不使用预览修改正式数据来代替回归。

2026-11-06 已正式发布前后端与 Excel 新分级。候选 19 项页面回归、43 项后端回归和正式入口 6 项页面回归通过，数据库及原镜像已备份；无生产迁移。发布证据见 `.runtime/mall-taxonomy-release-20261106-092039-mmyo43rh/发布说明.md`。
