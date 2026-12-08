#!/usr/bin/env node
// Check live application sources and shared UI; program_resource contains archived prototypes.
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const root = path.resolve(__dirname, '..');
const frontend = createRequire(path.join(root, 'apps/starter-app/frontend/package.json'));
const { parse } = frontend('@vue/compiler-sfc');
const { parse: parseTemplate } = frontend('@vue/compiler-dom');
const failures = [];
const counts = new Map();

function scan(directory, system) {
  for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
    const file = path.join(directory, entry.name);
    if (entry.isDirectory()) scan(file, system);
    else if (entry.name.endsWith('.vue')) inspect(file, system);
  }
}
function inspect(file, system) {
  const source = fs.readFileSync(file, 'utf8');
  const { descriptor, errors } = parse(source, { filename: file });
  if (errors.length) throw new Error(`${file}: ${errors.join('; ')}`);
  if (!descriptor.template) return;
  const ast = parseTemplate(descriptor.template.content);
  const report = (node, message) => failures.push(`${path.relative(root, file)}:${descriptor.template.loc.start.line + node.loc.start.line - 1}: ${message}`);
  const visit = node => {
    if (node.type !== 1) return;
    const attrs = node.props;
    const directive = attrs.find(p => p.type === 7 && p.name === 'backdrop-dismiss');
    if (directive) {
      counts.set(system, counts.get(system) + 1);
      if (node.tagType !== 0) report(directive, '遮罩指令必须绑定到实际原生遮罩，不能绑定第三方组件。');
      if (!/\bbackdropDismiss\s+as\s+vBackdropDismiss\b/.test(source)) report(directive, '缺少公共遮罩指令导入。');
    }
    if (node.tagType === 0) {
      const classes = attrs.find(p => p.type === 6 && p.name === 'class')?.value?.content || '';
      const namedMask = /(?:^|[\s-])(?:mask|backdrop|overlay)(?:$|[\s-])/.test(classes)
        && !/(?:button|icon|toggle|trigger|close)(?:$|\s)/.test(classes);
      const fullMask = /\b(?:fixed|absolute)\b/.test(classes) && /\binset-0\b/.test(classes) && /\bbg-/.test(classes);
      for (const prop of attrs) {
        if (prop.type !== 7 || prop.name !== 'on' || !prop.exp) continue;
        const event = prop.arg?.content;
        const selfClick = event === 'click' && prop.modifiers.some(m => (m.content || m) === 'self');
        if (['click', 'mousedown', 'mouseup', 'pointerdown', 'pointerup'].includes(event)
          && (directive || namedMask || fullMask || selfClick)) {
          report(prop, '遮罩不能直接用点击/按下/松开事件关闭，请使用 v-backdrop-dismiss 回调。');
        }
      }
    }
    node.children.forEach(visit);
  };
  ast.children.forEach(visit);
}
const systems = fs.readdirSync(path.join(root, 'apps')).filter(name => fs.existsSync(path.join(root, 'apps', name, 'frontend/src')));
systems.sort((a, b) => a === 'crm' ? -1 : b === 'crm' ? 1 : a.localeCompare(b));
for (const system of systems) {
  counts.set(system, 0);
  scan(path.join(root, 'apps', system, 'frontend/src'), system);
}
counts.set('platform-ui', 0);
scan(path.join(root, 'packages/platform-ui/src'), 'platform-ui');
for (const [system, count] of counts) console.log(`${system}: ${count} 处公共遮罩绑定`);
if (failures.length) {
  console.error(failures.join('\n'));
  process.exitCode = 1;
} else console.log('遮罩静态检查通过。第三方组件与浏览器手势仍需单独回归。');
