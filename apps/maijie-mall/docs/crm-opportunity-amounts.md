# CRM 读取商城项目金额

辅助费用按方案库独立自动保存为公共数据，无需保存商品新版本。已有生效方案时 auxiliaryFeeTotal、grossProfit 和 grossMarginRate 使用最新公共费用，A1、业务员报价和商品明细不变；尚无生效商品版本但已填写公共费用时，auxiliaryFeeApplicable 为 true 并返回 auxiliaryFeeTotal，breakdownComplete 仍为 false，未保存的商品报价不公开。接口字段及服务授权不变。

CRM 看板金额统一通过服务间接口读取，不再由浏览器请求普通商城项目列表：

```text
POST /api/internal/maijie-mall/v1/crm-opportunity-amounts
X-Internal-Service: crm-backend
X-Internal-Auth-Secret: <crm-backend 的内部服务凭据>
```

请求体为 `{"opportunityIds":["CRM项目ID"]}`，单次最多 500 个。商城中不存在的 CRM 项目不会出现在结果中。示例响应：

```json
{
  "ok": true,
  "data": {
    "items": [
      {
        "sourceOpportunityId": "CRM项目ID",
        "orderType": "产品销售",
        "breakdownComplete": true,
        "expectedOrderTotal": 160,
        "salespersonQuoteTotal": 160,
        "ownProductAmount": 100,
        "cooperativeProductAmount": 60,
        "a1Total": 90,
        "a0Total": 60,
        "bomTotal": 30,
        "auxiliaryFeeApplicable": true,
        "auxiliaryFeeTotal": 31,
        "grossProfit": 39,
        "grossMarginRate": 24.375,
        "hasPricingAnomaly": false,
        "pricingAnomalyCodes": [],
        "pricingAnomalyReasons": [],
        "pricingAnomalyReviews": [],
        "ownProductA1Total": 60
      }
    ]
  }
}
```

字段口径：

- `expectedOrderTotal`：预计订单总金额，等于当前生效方案的业务员报价总金额。
- `salespersonQuoteTotal`：兼容旧 CRM 客户端的字段名，与 `expectedOrderTotal` 相等。
- `ownProductAmount`：品牌按商城规则判定为“自有”的产品，其业务员报价金额合计。
- `cooperativeProductAmount`：商城产品属性为“外购”的产品，其业务员报价金额合计；CRM 展示名称为“合作产品金额”。
- `a1Total`：全部产品的 A1 金额合计，不区分自有或外购。
- `a0Total`、`bomTotal`：全部产品的方案 A0/BOM 金额合计，按方案单价 × 数量计算；项目销售再乘对应教室间数。优先使用方案保存的单价（包括管理员修改），未设置时读取产品档案同步价，仍为空按 0 汇总。缺少生效方案明细时返回 `null`。这两个字段不参与既有报价、毛利润和毛利率计算。
- `auxiliaryFeeApplicable`：产品销售、项目销售均为 `true`（已有生效方案且金额拆分完整时）。
- `auxiliaryFeeTotal`：方案承担的辅助费用合计；项目销售也支持手填费用，未填写时返回 `0`。项目费用按整个方案计入一次，不乘教室间数或分摊至商品；旧自动计价格式的项目费用仍忽略。总毛利润、毛利率扣除该费用。
- 产品销售、项目销售都将产品成本 `a1Total` 和辅助费用 `auxiliaryFeeTotal` 分开返回，CRM 可分别展示；两者相加为总成本。
- `grossProfit`：两种销售均为 `expectedOrderTotal - a1Total - auxiliaryFeeTotal`。
- `grossMarginRate`：`grossProfit / expectedOrderTotal * 100`，保留四位小数；总金额为 0 时返回 0。
- `hasPricingAnomaly`：当前生效方案经异常审核处理后是否仍存在价格异常。已确认非异常且内容未变化的版本不再计入；新版本不继承结论。详见 [方案异常审核接口](solution-anomaly-reviews.md)。
- `pricingAnomalyCodes`：供 CRM 判断标识的稳定编码，可能包含 `A1_MISSING`、`PRODUCT_UNMATCHED`、`GROSS_MARGIN_ABNORMAL`。
- `pricingAnomalyReasons`：与编码同顺序的展示文字，分别为“A1缺失”、“商品未匹配”、“毛利异常”。
- `pricingAnomalyReviews`：当前生效方案中已填写的人工异常说明，未填写返回空数组。每项包含 `solutionId`、`solutionName`、`projectName`、`reason`、`roleNotes`、`status`（`pending` 未填齐、`confirmed_normal` 四栏填齐已确认非异常、`invalidated` 已失效、`revoked` 已撤销）。`roleNotes` 包含 `sales_manager`、`sales_supervisor`、`business`、`finance` 中已填写的栏，每栏为 `{content,userId,userName,writtenAt}`。历史单栏说明迁入财务，需补齐其余三栏。说明独立于 `hasPricingAnomaly`，确认非异常后仍返回；撤销/失效保留内容及状态。一个 CRM 商机关联多个商城项目时逐项返回，不覆盖。只提供只读说明和作者时间，不返回内容校验值或操作权限；CRM 按当前人员商机可见范围请求和展示。
- `ownProductA1Total`：旧接口兼容字段，仅表示自有产品 A1 成本，不得再用于 CRM 的“自有产品金额”。

`ownProductAmount + cooperativeProductAmount` 始终等于 `expectedOrderTotal`。业务员报价、A1、自有/外购判定、产品数量和项目销售教室数量均复用商城当前生效方案的计算口径。

价格异常与商城异常审核共用判断：A1 单价为空时返回 `A1_MISSING`；Excel 匹配状态仍为待匹配时返回 `PRODUCT_UNMATCHED`。产品销售和项目销售均按每张商城单据当前生效方案的整单 A1 综合毛利率 `(报价合计 - A1 成本合计 - 订单承担的辅助费用) / 报价合计 * 100` 判断：产品销售高于 20% 或低于 0%，项目销售高于 35% 或低于 20%，返回 `GROSS_MARGIN_ABNORMAL`。不使用单行毛利率或跨商城单据的平均值，辅助费用整单扣除一次。两种类型的正常区间均含端点；参与整单合计的 A1 缺失或报价合计不大于 0 时，不推算整单毛利异常。金额与既有审核豁免口径不变。

尚未保存生效版本时，商品金额可为空；已独立保存的公共辅助费用仍可返回。旧数据只有项目投影金额、无法追溯当前生效明细时，`breakdownComplete=false`；此时保留 `salespersonQuoteTotal` 和 `ownProductA1Total` 兼容值，除已公开的辅助费用外其余拆分字段返回 `null`，CRM 不应把不完整数据展示为 0。

经营统计表按“单据编号”创建独立的商城项目；Excel 的“商机名称”只建立 CRM 金额关联，不替换商城项目名称。一个 CRM 商机对应多张单据时，接口汇总这些商城项目的当前生效方案金额。

自有产品判定与商城“产品属性”一致：品牌包含“迈杰”“优学”“宝诺”或“定制”的产品视为自有，其余均视为外购/合作产品。产品销售的教室数量固定按 1 计算，项目销售按每种教室的教室数量计算。

`GET /api/maijie-mall/integrations/crm/opportunities/{source_opportunity_id}/solution-products` 也会在 `data.own_product_a1_total`、`data.opportunity.own_product_a1_total` 和 `data.solution.own_product_a1_total` 返回同一个值，供 CRM 的方案详情集成使用。
