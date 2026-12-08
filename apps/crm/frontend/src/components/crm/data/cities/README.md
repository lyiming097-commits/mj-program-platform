# 客户地图市界快照

- 边界源：`https://geo.datav.aliyun.com/areas_v3/bound/{provinceCode}_full.json`（仅构建时获取）。
- 名称、代码、层级：后台管理区域 API；外部文件只提供绘图几何，不提供运行时地区选项。
- 遮罩：原 `../china.json`，先按 ECharts 的 UTF8 编码解码，再使用 GEOS 做市界与省界交集。保留原省轮廓，绝不把来源中超出该轮廓的岛屿补回。
- 直辖市保持整体；省直辖县级区划和港澳按后台目录的市级分组合并边界，不展示区县下钻。
- 台湾来源无市界；三沙在现有遮罩外。两者保留后台城市列表与客户查看，不伪造地图块。
- `manifest.json` 记录目录版本、省界 SHA256、各省几何数量与缺失列表。35 个 JSON 文件为生成产物，不手工编辑。

重建（在独立工具环境安装 Shapely 2，不修改应用依赖）：

```sh
python frontend/scripts/build-customer-city-maps.py --regions /path/to/platform-regions.json --source-cache /path/to/datav-sources
```

重建后运行前端 `customer-city-map.test.mjs`、`customer-map-categories.browser.test.mjs`，并检查剪裁后的多边形与原省界差集面积接近零。
