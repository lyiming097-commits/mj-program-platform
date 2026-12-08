# 数据统计双子页签正式发布

用户明确授权正式发布后，于 **2026-11-18 14:00:17（上海时间）** 将已确认的“数据总览／产值统计”拆分正式上线。

正式地址：<https://oa.hzmaijie.com:4433/after-sales-2/presales-platform/>。从“销售管理 → 迈杰服务 → 售前服务 → 数据统计”进入。

## 已上线内容

- 主导航继续为项目管理、任务中心、数据统计；数据统计下显示数据总览、产值统计，默认数据总览。
- 数据总览包含经营概览、指标、图表、近期项目及人员工作量入口；产值统计包含项目面积、金额确认、个人汇总及维护、导出、打印。
- 两页分别保留筛选、分页和滚动位置；隐藏页签停止轮询，切换保留内容。支持旧链接定位、前进后退、刷新及详情返回。
- 键盘切换、未保存提示、提交中保护、计分失败与409输入保留沿用已验证行为。

## 构建与验证

本轮仅发布前端，两处组件修改与已验收预览的SHA-256一致。基于上一正式发布冻结源码叠加已确认修改，共716个源文件；共享包固定为生产版本，未带入其他待发布修改。统一配置预检及构建均显式指定 `server.env.docker`。

- 隔离源码10项浏览器测试通过；真实生产构建产物3项关键浏览器测试通过，覆盖子页签、旧链接、独立状态、静默更新、滚动恢复、计分保护和409。其余场景已由源码及此前预览回归验证。
- 候选Nginx在无网络环境逐项读取172个新旧静态文件并校验哈希与权限；保留旧哈希资源，兼容已打开的页面。
- 正式公网15项页面、健康及匿名访问边界检查通过；171个实际使用的静态资源与候选SHA-256一致。
- 前后端均健康；后端镜像、容器及启动时间保持原值，其他98个正式容器的ID、镜像及启动时间未变；切换期间平台运行配置未变；准备期检测到费用应用独立更新门户登记，已核实迈杰服务登记及登录服务不变，保留该更新后重新核验基线。
- 本轮未执行数据库迁移、数据库恢复或生产业务测试写入。真实钉钉设备会话未参与自动验收；登录后交互使用模拟接口，公网匿名接口仍按原权限返回401。

切换及验证耗时 **25.12秒**。前端镜像：`sha256:cb548b9368e688ca6cbe397bb55474e1f97ee7adb7b10c7714ba57a7d5619bb6`。

## 备份与回退

发布备份：`backups/apps/after-sales-2/release-statistics-tabs-20261118-054852/`。写入前确认底层为 `/dev/sda` 的XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。包含旧前端镜像、旧静态资源、冻结源码、运行配置及校验清单。

本次只重建 `after-sales-2-frontend`，保留旧镜像及可直接执行的前端回退Compose；无需恢复业务数据库。成功批次带 `opened` 标记，禁止直接重复运行 `publish.py`。`:server`标签及当前发布指针已更新。首次镜像封装曾因Dockerfile错误使用镜像ID触发仓库解析失败；改为已备份的本地镜像标签后完成封装，该封装失败未影响运行服务。第一次切换后，默认Python缺少HTTPS支持导致公网校验无法执行，已自动回退原前端；随后更换为已验证HTTPS能力的系统 `/usr/bin/python3` 并增加切换前HTTPS预检后重新发布，未恢复或修改数据库。第一次尝试记录保留在 `attempt-1-https-interpreter/`。

证据：[发布结果](verification/release-statistics-tabs-2026-11-18/deployment.json)、[公网检查](verification/release-statistics-tabs-2026-11-18/production-http.json)、[上线健康](verification/release-statistics-tabs-2026-11-18/post-release-check.json)、[静态资源](verification/release-statistics-tabs-2026-11-18/candidate-static-integrity.json)、[源码浏览器测试](verification/release-statistics-tabs-2026-11-18/browser-release-check.log)、[构建产物浏览器测试](verification/release-statistics-tabs-2026-11-18/dist-browser-check.log)。布局截图与开发说明见[双子页签预览记录](statistics-tabs-preview-2026-11-18.md)，其中未发布说明为当时状态。
