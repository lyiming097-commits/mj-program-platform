# 甘特任务卡片左右拖动排期

桌面周历任务卡片支持直接按住并左右拖动。跨日任务以拖动所在日期计算位移，同时移动起止日期、保持工期。原位置淡化，目标日期高亮，跟随鼠标的预览显示任务和完整新日期；反馈不再挤动周历。

松开后展示原日期、新日期，确认后只保存当前任务到草案，发布后才改变生效排期。尚无草案时先引导创建空草案，随后继续确认本次拖动日期。取消、Esc、移出日历及移回原日期不保存，也不会误打开任务属性。单击或键盘打开任务属性后仍可填写日期。

日历卡片采用指针捕获和移动阈值，待排池继续使用原生拖放。仅允许在原车间调整；锁定、已开工、已完成和只读方案沿用原限制。读取失败、查询刷新、方案版本变化、切换查看范围、权限变化、指针取消、窗口失焦及卸载时清理拖动状态和监听。后台版本、幂等、审计、发布与办理校验不变，没有后端、数据库或手机页面修改。

## 验证与截图

| 范围 | 结果 |
| --- | --- |
| 甘特完整浏览器回归 | 19 项通过，覆盖周历、待排池、各车间、日内列表、权限、草案、发布及冲突 |
| App 综合浏览器回归 | 10 项通过，覆盖导航、筛选、未保存保护及原手机办理／附件入口 |
| 日期规则 | 4 项通过，含跨日平移、跨年、DST、部分日期及旧链接 |
| 真实鼠标定向回归 | 在 1440×900、1024×768 验证目标高亮、不挤动周历、取消／无效落点、点击与键盘、首次建草案保留日期、原工期、左右移动、保存、409 和只读限制 |
| 构建 | 使用 `server.env.docker` 完成隔离源码正式配置候选构建 |

完整浏览器回归后，拆分了预览日期与操作提示，定向复验拖动及现有新建草案弹窗三项通过；随后将原日期落下无操作的判断限定在日历指针交互，保留待排池原有的部分日期补齐行为，最终构建的两项真实拖动场景亦全部通过。最终候选及复验结果见[机器汇总](evidence/gantt-card-drag-20261127/verification-summary.json)。各轮日志均保留，不重复累计同一用例。

人工核对页面没有横向溢出，预览提示完整，周历位置稳定。截图来自隔离测试身份及后端，不写正式任务。

- 拖动预览：[1440](evidence/gantt-card-drag-20261127/gantt/card-drag-1440.png)、[1024](evidence/gantt-card-drag-20261127/gantt/card-drag-1024.png)。
- 首次拖动创建草案后的[日期确认](evidence/gantt-card-drag-20261127/gantt/card-drag-confirm-1440.png)。

## 候选与交付边界

候选、修改前文件、差异、源码及日志位于新盘 `backups/production-scheduling-gantt-card-drag-20261127-owixqp85/`。写入前确认底层为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。构建入口：

```bash
python3 scripts/frontend-release.py build --app production-scheduling \
  --env-file server.env.docker \
  --source-root /usr/local/mj_program_platform/backups/production-scheduling-gantt-card-drag-20261127-owixqp85/source \
  --out-dir /usr/local/mj_program_platform/backups/production-scheduling-gantt-card-drag-20261127-owixqp85/dist
```

实现及本次验证已完成；无新增技术债务、临时业务妥协或已知新增风险，无待排修复优先级。保留工作树内其他修改及既有业务限制。仅待用户核对[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling)后另行确认正式发布；本次未更新正式服务，正式登录态上线验证亦未执行。
