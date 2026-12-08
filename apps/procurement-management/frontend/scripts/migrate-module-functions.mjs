/**
 * Reproducible, dependency-selected migration of the six remaining V2.3 modules.
 * Outputs ES modules: no eval, iframe, source HTML page or global script injection.
 * Each original free binding is explicitly scoped to the supplied business context.
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parse } from '@babel/parser';
import { walkIdentifiers } from '@vue/compiler-core';
import postcss from 'postcss';
import { chromium } from 'playwright';
import { pathToFileURL } from 'node:url';
import MagicString from 'magic-string';

const frontend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const html = await fs.readFile(path.resolve(frontend, '../../../迈杰采购订单管理系统-V2.3.html'), 'utf8');
const scripts = text => [...text.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/gi)].map(match => match[1]);
const outer = scripts(html);
const integrated = Buffer.from(html.match(/const encoded = "([A-Za-z0-9+/=]+)"/)[1], 'base64').toString('utf8');
const inner = scripts(integrated);
const output = path.join(frontend, 'src/modules/migrated');
await fs.mkdir(output, { recursive: true });
for(const file of await fs.readdir(output))if(file.endsWith('.js'))await fs.unlink(path.join(output,file));

function freeIds(node) {
  const found = new Set();
  walkIdentifiers(structuredClone(node), (id, parent, stack, referenced, local) => {
    if (!local && (referenced || parent?.type === 'AssignmentExpression' && parent.left === id || parent?.type === 'UpdateExpression')) found.add(id.name);
  }, true);
  return found;
}

function rewrite(source, node, names) {
  const edits = new Map();
  walkIdentifiers(structuredClone(node), (id, parent, stack, referenced, local) => {
    if (local || !names.has(id.name) || !(referenced || parent?.type === 'AssignmentExpression' && parent.left === id || parent?.type === 'UpdateExpression')) return;
    const shorthand = parent?.type === 'ObjectProperty' && parent.shorthand && parent.value === id;
    edits.set(id.start, { end: id.end, text: `${shorthand ? id.name + ': ' : ''}ctx.${id.name}` });
  }, true);
  const code=new MagicString(source);
  for(const[start,edit]of edits)code.overwrite(start,edit.end,edit.text);
  const visit=value=>{
    if(!value||typeof value!=='object')return;
    if(Array.isArray(value)){value.forEach(visit);return;}
    if(['CallExpression','OptionalCallExpression'].includes(value.type)&&['MemberExpression','OptionalMemberExpression'].includes(value.callee.type)&&!value.callee.computed&&value.callee.property.name==='addEventListener'){
      code.prependLeft(value.callee.object.start,'ctx.listen(');
      code.overwrite(value.callee.object.end,value.arguments[0]?.start||value.end-1,', ');
    }
    if(value.type==='AssignmentExpression'&&value.operator==='='&&value.left.type==='MemberExpression'&&!value.left.computed&&/^on[a-z]+$/.test(value.left.property.name)){
      code.prependLeft(value.left.object.start,'ctx.handle(');
      code.overwrite(value.left.object.end,value.right.start,`, '${value.left.property.name}', `);
      code.appendLeft(value.end,')');
    }
    for(const[key,child]of Object.entries(value))if(!['loc','extra','comments','tokens'].includes(key))visit(child);
  };visit(node);
  return code.slice(node.start,node.end);
}

function category(name) {
  if (/supplier|srImport/i.test(name)) return 'supplier';
  if (/^(sc|fm|pp|closeout)|payment|invoice|expense/i.test(name)) return 'settlement';
  if (/settings|template|combobox/i.test(name)) return 'settings';
  if (/bomManage/i.test(name)) return 'bom';
  if (/workshop|sheet|capacity/i.test(name)) return 'workshop';
  if (/task|urge/i.test(name)) return 'tasks';
  return 'common';
}

async function migrate(family, sourceScripts, roots, overrides, extraNames = []) {
  const programs = sourceScripts.map(source => ({ source, nodes: parse(source, { sourceType: 'script' }).program.body }));
  const bindings = new Map(), definitions = new Map();
  for (const [phase, { source, nodes }] of programs.entries()) for (const node of nodes) {
    const rows = node.type === 'FunctionDeclaration' ? [[node.id.name, node]] : node.type === 'VariableDeclaration' ? node.declarations.filter(d => d.id.type === 'Identifier').map(d => [d.id.name, d]) : [];
    for (const [name, declaration] of rows) {
      const item = { name, node: declaration, source, phase, kind: node.kind, fn: node.type === 'FunctionDeclaration' };
      if (!bindings.has(name)) bindings.set(name, item);
      else if (item.fn) bindings.set(name, item);
      if (!definitions.has(name)) definitions.set(name, []);
      definitions.get(name).push(item);
    }
  }
  const selected = new Set(roots), effects = new Set();
  // Later settlement patches are authoritative and must retain their captured originals.
  for (const { nodes } of programs.slice(1)) for (const node of nodes) {
    if (node.type === 'FunctionDeclaration') selected.add(node.id.name);
    if (node.type === 'VariableDeclaration') for (const d of node.declarations) if (d.id.name) selected.add(d.id.name);
    if (node.type === 'ExpressionStatement' && node.expression.type === 'AssignmentExpression' || node.type === 'ForOfStatement') effects.add(node);
  }
  const first = programs[0];
  for (const node of first.nodes) {
    if (node.type === 'ExpressionStatement' && /^(orders|purchaseExpenseTasks|purchaseInvoiceRecords)\.forEach/.test(first.source.slice(node.start, node.end))) effects.add(node);
    if (node.type === 'ExpressionStatement' && node.expression.type === 'AssignmentExpression' && node.expression.left.type === 'Identifier' && !overrides.has(node.expression.left.name)) effects.add(node);
  }
  let changed = true;
  while (changed) {
    changed = false;
    const add = name => { if (bindings.has(name) && !overrides.has(name) && !selected.has(name)) { selected.add(name); changed = true; } };
    for (const name of selected) {
      if (overrides.has(name)) continue;
      for (const item of definitions.get(name) || []) for (const dep of freeIds(item.fn ? item.node : item.node.init)) add(dep);
    }
    for (const node of effects) for (const dep of freeIds(node)) add(dep);
  }
  for (const name of overrides) selected.delete(name);
  const names = new Set([...bindings.keys(), ...overrides, ...extraNames, 'window', 'document', 'localStorage', 'sessionStorage', 'confirm']);
  const functions = new Map(), phases = programs.map(() => []), manifest = [];
  for (const name of selected) {
    const item = bindings.get(name); if (!item) continue;
    if (item.fn) {
      const group = category(name), code = `ctx.${name} = ${rewrite(item.source, item.node, names)};`;
      if (!functions.has(group)) functions.set(group, []);
      functions.get(group).push({ code, phase: item.phase });
      manifest.push({ name, family, group, sourceLine: item.node.loc.start.line, kind: /innerHTML|querySelector|createElement/.test(code) ? 'view' : 'domain' });
    } else phases[item.phase].push({ position: item.node.start, code: `ctx.${name} = ${item.node.init ? rewrite(item.source, item.node.init, names) : 'undefined'};` });
  }
  for (let phase = 0; phase < programs.length; phase++) for (const node of effects) if (programs[phase].nodes.includes(node)) phases[phase].push({ position: node.start, code: rewrite(programs[phase].source, node, names) });
  // Public host bridges are explicit imports, not an embedded global script.
  if(family === 'procurement') phases[0].push({position:Infinity,code:'ctx.window.mjProcurementPayments = { query:ctx.procurementPaymentSummary, submit:ctx.submitProcurementPayment, submitBatch:ctx.submitProcurementPaymentBatch };'});
  const imports = [], installs = [];
  for (const [group, items] of functions) {
    let chunk = [], size = 0, part = 0;
    async function flush() {
      if (!chunk.length) return;
      const file = `${family}-${group}-${++part}.js`, symbol = `${family}_${group}_${part}`;
      await fs.writeFile(path.join(output, file), `// Generated from V2.3 by scripts/migrate-module-functions.mjs.\nexport function install(ctx) {\n${chunk.join('\n\n')}\n}\n`);
      imports.push(`import { install as ${symbol} } from './${file}';`); installs.push(`${symbol}(ctx);`); chunk = []; size = 0;
    }
    for (const item of items) { if (size + item.code.length > 35000) await flush(); chunk.push(item.code); size += item.code.length; }
    await flush();
  }
  const initNames = [];
  for (const [index, items] of phases.entries()) {
    const file = `${family}-initialize-${index}.js`, symbol = `${family}_init_${index}`;
    await fs.writeFile(path.join(output, file), `// Generated initialization; source declaration order is significant.\nexport function initialize(ctx) {\n${items.sort((a,b) => a.position-b.position).map(i=>i.code).join('\n')}\n}\n`);
    imports.push(`import { initialize as ${symbol} } from './${file}';`); initNames.push(symbol);
  }
  await fs.writeFile(path.join(output, `${family}.js`), `${imports.join('\n')}\nexport function install${family}(ctx) { ${installs.join(' ')} }\nexport const initializers = [${initNames.join(',')}];\nexport const migratedBindings = ${JSON.stringify([...selected])};\n`);
  return manifest;
}

const outerOverrides = new Set(['render','renderNav','updateModuleChrome','showToast','scFrame','guardAccountOperation','requestAccountSwitch','renderDetail','bindAllResizableModals']);
const originalBindings=new Set(parse(outer[3],{sourceType:'script'}).program.body.flatMap(node=>node.type==='FunctionDeclaration'?[node.id.name]:node.type==='VariableDeclaration'?node.declarations.map(d=>d.id.name).filter(Boolean):[]));
const libraryGlobals=[...freeIds(parse(outer[2],{sourceType:'script'}).program)].filter(name=>originalBindings.has(name));
const outerManifest = await migrate('procurement', [outer[3], outer[6], outer[7]], [
  'renderPaymentView','renderPurchaseInvoiceView','renderPurchaseExpenseView','renderSupplierRelationsBoard','bindSupplierRelationsBoard','exportSupplierRelations',
  'renderTaskSystemView','exportTaskSystem','renderBomManageBoard','exportBomManage','renderSettingsView','saveProcurementSettings','exportProcurementSettings',
  'restoreProcurementPayments','restoreCloseoutFinance','closeProcurementTaskModal','submitProcurementTask','closeSupplierOrderDetailModal',
  ...libraryGlobals,
], outerOverrides);

const innerOverrides = new Set(['render','renderDetail','renderSidebar','showToast','renderTaskActionModal','openTaskActionModal','saveLocalData','persistLocalData','postHostMessage']);
// Later workflow and assembly-sheet patches also change workshop task identity,
// kit prerequisites and the assembly inbox. Keep those final overrides in order.
for(const name of ['renderNodeStageOperationPanel','renderWorkshopMobileBoard','appLocalStorage','appStateSnapshot'])innerOverrides.add(name);
const innerBindings=new Set(parse(inner[1]+'\n'+inner[3],{sourceType:'script'}).program.body.flatMap(node=>node.type==='FunctionDeclaration'?[node.id.name]:node.type==='VariableDeclaration'?node.declarations.map(d=>d.id.name).filter(Boolean):[]));
const patchDependencies=[...new Set([10,13].flatMap(index=>[...freeIds(parse(inner[index],{sourceType:'script'}).program)]))].filter(name=>innerBindings.has(name));
const innerManifest = await migrate('workshop', [inner[1]+'\n'+inner[3]], [
  'renderWorkshopScheduleBoard','bindWorkshopScheduleBoard','renderWorkshopCapacityPlanModal','saveWorkshopCapacityPlanModal','saveWorkshopShortBoardCapacityPlan',
  'renderWorkshopHandoffModal','saveWorkshopHandoffModal','renderWorkshopProductionCompleteModal','saveWorkshopProductionCompleteModal',
  'renderSheetWorkshopAxisCompletionModal','saveSheetWorkshopAxisCompletionModal','closeTaskActionModal','workshopTaskByKey',
  'bindWarehouseProductionButtons',
  ...patchDependencies,
], innerOverrides);
const patchGlobals=new Set([...innerBindings,...innerOverrides,'window','document','localStorage','sessionStorage','confirm','mjFlexibleWorkflow']);
const patchCode=[10,13].map(index=>{
  let source=inner[index];
  // Printing uses an App-owned print surface, without an embedded business page.
  if(index===13){const start=source.indexOf('  function printSheet('),end=source.indexOf("  document.addEventListener('click'",start);source=source.slice(0,start)+"  function printSheet(orderId, sheetId) { const {sheet}=lookup(orderId,sheetId); ctx.printAssemblySheet(sheetHtml(sheet),sheet.number); }\n"+source.slice(end);}
  return parse(source,{sourceType:'script'}).program.body.map(node=>rewrite(source,node,patchGlobals)).join('\n');
}).join('\n');
await fs.writeFile(path.join(output,'workshop-final-patches.js'),`// Final flexible-workflow and assembly-sheet overrides from V2.3 scripts 10 and 13.\nexport function initializeWorkshopPatches(ctx) {\n${patchCode}\n}\n`);

const libraryBindings=new Set([...originalBindings,'window','document','localStorage','sessionStorage','confirm']);
const librarySource=[outer[1],outer[2]].map(source=>parse(source,{sourceType:'script'}).program.body.map(node=>rewrite(source,node,libraryBindings)).join('\n')).join('\n');
await fs.writeFile(path.join(output,'product-library.js'), `// Original product catalog editor, scoped to this App.\nexport function initializeProductLibrary(ctx) {\n${librarySource}\n}\n`);
await fs.writeFile(path.join(output, 'manifest.json'), JSON.stringify({ source:'迈杰采购订单管理系统-V2.3.html', modules:outerManifest.concat(innerManifest) }, null, 2)+'\n');

// Extract individual static forms only. The page shell/navigation are never copied.
let styleSources;
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
try {
  const page=await browser.newPage();
  await page.goto(pathToFileURL(path.resolve(frontend,'../../../迈杰采购订单管理系统-V2.3.html')).href);
  await page.waitForTimeout(400);
  const collect=()=>Object.fromEntries([...document.querySelectorAll('.modal-backdrop[id]')].filter(e=>!e.parentElement.closest('.modal-backdrop')).map(e=>[e.id,e.outerHTML]));
  const forms=await page.evaluate(collect);
  await fs.writeFile(path.join(frontend,'src/data/settings-defaults.json'),JSON.stringify(await page.evaluate(()=>({settings:{...defaultAppSettings,productLibrary:undefined},lineColumns:lineColumnCatalog})),null,2)+'\n');
  const frame=page.frames().find(f=>f!==page.mainFrame());
  const workshopForms=await frame.evaluate(collect);
  const css=()=>[...document.styleSheets].flatMap(sheet=>{try{return [...sheet.cssRules].map(rule=>rule.cssText);}catch{return [];}}).join('\n');
  styleSources=[['procurement',await page.evaluate(css)],['workshop',await frame.evaluate(css)]];
  const ids=source=>parse(source,{sourceType:'script'}).program.body.filter(node=>node.type==='VariableDeclaration').flatMap(node=>node.declarations.flatMap(d=>d.init?.type==='CallExpression'&&d.init.callee.type==='MemberExpression'&&d.init.callee.property.name==='getElementById'&&d.init.arguments[0]?.type==='StringLiteral'?[d.init.arguments[0].value]:[]));
  await fs.writeFile(path.join(output,'forms.json'),JSON.stringify({procurement:forms,workshop:workshopForms,ids:{procurement:ids(outer[3]),workshop:ids(inner[3])}})+'\n');
} finally {await browser.close();}
for(const [name,css] of styleSources){
  const ast=postcss.parse(css);
  // Keep the prototype's layout contract only. Platform tokens and App styles own
  // colors, type, borders, shadows, controls and state presentation.
  const layoutProperty=/^(display|position|inset(-.*)?|top|right|bottom|left|z-index|width|height|min-(width|height)|max-(width|height)|flex(-.*)?|grid(-.*)?|align-.*|justify-.*|place-.*|order|gap|row-gap|column-gap|overflow(-.*)?|padding(-.*)?|margin(-.*)?|box-sizing|table-layout|border-collapse|border-spacing|vertical-align|text-align|white-space|word-break|overflow-wrap|text-overflow|object-fit|object-position|cursor|pointer-events|touch-action|user-select|list-style(-.*)?|appearance|resize|content|transform(-.*)?|visibility)$/;
  ast.walkDecls(declaration=>{if(!layoutProperty.test(declaration.prop))declaration.remove();});
  ast.walkAtRules(rule=>{if(/keyframes$/.test(rule.name))rule.remove();});
  ast.walkRules(rule=>{
    if(!rule.nodes.length){rule.remove();return;}
    const prefix=`.procurement-modules${name==='workshop'?'.workshop-module':''}`;
    rule.selectors=rule.selectors.map(selector=>/^(html|body|:root)(?=[\s.#:[>+~]|$)/.test(selector)?selector.replace(/^(html|body|:root)/,prefix):`${prefix} ${selector}`);
  });
  await fs.writeFile(path.join(frontend,`src/styles/${name}-modules.css`),'/* Generated structural layout only; visual design lives in module-theme.css. */\n'+ast.toString());
}
console.log(JSON.stringify({procurementFunctions:outerManifest.length,workshopFunctions:innerManifest.length}));
