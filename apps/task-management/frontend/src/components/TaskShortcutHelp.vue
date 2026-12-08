<script setup>
const groups = [
  { name: "新增与编辑", items: [
    ["Tab", "在选中节点下新增子级"],
    ["Enter", "在选中节点后新增同级"],
    ["直接输入", "替换选中节点的文字并进入编辑"],
    ["双击 / F2", "全选节点文字并进入编辑"],
    ["Ctrl + Z", "编辑中撤销本次输入，退出编辑后清空文字撤销历史"],
    ["Esc", "退出当前标题编辑；取消尚未提交的输入"],
  ], note: "新增类型由设置中的任务模式决定。编辑中按 Enter / Tab 只保存并回到选中态，再按一次才新增。标签允许留空；固定根不支持新增同级，历史日期不能新增任务。" },
  { name: "选择与剪贴板", items: [
    ["Ctrl + 单击", "添加或取消一个选中节点"],
    ["Ctrl + C", "复制：单选仅当前，多选包含全部下级"],
    ["Ctrl + X", "剪切选中节点，成功粘贴后才移动"],
    ["Ctrl + V", "粘贴到选中节点下面"],
    ["Esc", "在画布取消待粘贴的剪切；拖动、框选或菜单优先取消当前操作"],
  ], note: "空白画布按住左键拖动可框选，按住 Ctrl 可追加选择。引用从右键菜单选择，再使用 Ctrl + V 粘贴。" },
  { name: "搜索与画布", items: [
    ["Ctrl + F", "打开脑图搜索"],
    ["Enter / Shift + Enter", "搜索框内定位下一个／上一个结果"],
    ["Ctrl + Z", "撤销最近一次支持撤销的结构操作，最多三步"],
    ["Ctrl + Shift + Z / Ctrl + Y", "恢复刚撤销的结构操作"],
    ["↑ ↓ ← →", "画布获得焦点时平移画面"],
    ["双指滑动", "平移画布；任务池、公司／部门列表内上下滚动"],
    ["鼠标滚轮", "缩放画布；任务池、公司／部门列表内上下滚动"],
    ["双指捏合 / Ctrl + 滚轮", "缩放画布"],
    ["+ / −", "画布获得焦点时放大／缩小"],
    ["Shift + F10", "打开获得焦点节点的右键菜单"],
  ], note: "撤销后进行新的操作会清空恢复分支；切换视图或离开页面后清空。以撤销／恢复按钮的可用状态为准，输入框保留文字自身的快捷键。" },
];
</script>

<template>
  <div class="space-y-4 text-sm text-slate-600" data-ai-surface="task.shortcuts.help">
    <p class="text-xs leading-5 text-slate-500">以下操作在对应节点可操作时生效；Mac 可用 ⌘ 替代 Ctrl。</p>
    <section v-for="group in groups" :key="group.name">
      <h4 class="mb-2 font-medium text-slate-900">{{ group.name }}</h4>
      <dl class="divide-y divide-slate-100">
        <div v-for="[keys, description] in group.items" :key="keys" class="grid grid-cols-[160px_minmax(0,1fr)] gap-3 py-2">
          <dt><kbd class="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-sans text-xs text-slate-700">{{ keys }}</kbd></dt>
          <dd class="leading-5">{{ description }}</dd>
        </div>
      </dl>
      <p class="mt-2 text-xs leading-5 text-slate-500">{{ group.note }}</p>
    </section>
  </div>
</template>
