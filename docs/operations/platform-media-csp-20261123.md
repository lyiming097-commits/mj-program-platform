# 平台 Blob 媒体策略修复（2026-11-23）

平台业务页面通过鉴权请求读取视频，再使用 `URL.createObjectURL` 生成 Blob 播放地址。原全局 CSP 未指定 `media-src`，回退到 `default-src 'self'` 后，浏览器拒绝该地址，提议录屏显示黑屏、0:00 及播放失败。

## 配置与上线

- `docker/gateway/nginx.conf` 的默认策略和 `/competitive/` 专用策略均增加 `media-src 'self' blob:`，允许同源及 Blob 音视频。
- 保留原型 HTML 专用预览页已有的 sandbox 和 `media-src data: blob: https:`。
- 同步 `.runtime/nginx.conf` 和运行中网关实际挂载文件，通过 `nginx -t` 后，于北京时间 2026-11-23 14:49 平滑 reload。
- 本次没有构建镜像、重建容器或修改业务数据。原有工作树修改保留。

## 验证

- 公网首页、Auth、Portal、原型管理、CRM、竞品、任务管理均返回 HTTP 200 和新的媒体策略；原型预览页专用策略保持原样。
- 使用线上静态页面、实际响应策略和隔离业务 API，在 Chromium 149 中播放原问题 WebM（946565 字节、VP8、7.290199 秒）。内部平台及独立后台均播放至结束，无媒体错误或 CSP 拦截。
- 网关、两端前端及相关后端健康，网关容器 ID、启动时间、重启次数均未变化。
- `nginx -t` 存在改动前已有的 `variables_hash` 优化告警，配置语法检查通过。
- 临时验证结果：`/tmp/gateway-media-src-headers.json`、`/tmp/proposal-video-released.json`；截图为 `/tmp/proposal-video-{internal,source}-released.png`。浏览器业务响应使用隔离数据，未向生产业务 API 写入验收数据。

## 备份与回退

备份位于新盘 `/data/disk1/backups/mj_program_platform/gateway-media-src-20261123-064512/`，平台路径为 `backups/gateway-media-src-20261123-064512/`。保留原模板、原运行配置、原实际挂载配置及校验摘要。

运行中网关绑定的是旧的已删除文件节点，与主机当前 `.runtime/nginx.conf` 的 inode 不同。此次在核对原配置 SHA-256 后，同步了该挂载节点，恢复只读挂载并重新校验、reload；主机运行配置与容器配置的 SHA-256 现已一致。

回退时从备份恢复本次新增的两处媒体指令，并同步主机运行配置和网关实际读取的配置，确认原型预览及其他已有配置不被覆盖，再运行 `docker exec mj_gateway nginx -t` 和 `docker exec mj_gateway nginx -s reload`。核验公网响应头；不能仅凭主机配置或 reload 命令成功判断生效。后续重新生成运行配置会从已更新模板保留本次策略。
