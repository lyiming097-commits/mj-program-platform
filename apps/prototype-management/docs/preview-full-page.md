# 原型预览整页工作区

内部平台桌面原型文件、文件夹和本地试预览采用整页容器；其他附件及手机不变。顶部提供返回、文件名和大小，保留左右分栏及原操作。根部宿主隐藏并挂起底层页面，返回恢复原状态和焦点；不增加 URL 或历史记录，不使用浏览器全屏 API。

整页使用具名 main，无模态焦点锁。确认框、区域选择和批注保持模态；返回与 Esc 沿用未保存和忙碌保护，退出释放活动预览资源。附件任务面板接入当前工作区并避让右侧操作区。

完整实现与验收记录：`/usr/local/mj_prototype_proposal/docs/原型预览/工作区与附件/原型预览整页工作区.md`、`preview-full-page-verification.md`。

统一前端预览：`https://oa.hzmaijie.com:4433/__preview/start?app=prototype-management`。本轮未更新生产容器、共享包或网关。
