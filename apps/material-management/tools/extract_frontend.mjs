// One-time migration provenance only. Do not rerun: reviewed implementation has diverged.
// Development extraction: copied components have no runtime imports from product-archive.
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
const root=path.resolve(import.meta.dirname,'../../..');
const require=createRequire(path.join(root,'apps/product-archive/frontend/package.json'));
const {parse:parseSfc}=require('@vue/compiler-sfc');
const {baseParse,compile}=require('@vue/compiler-dom');
const {parse}=require('@babel/parser');
const source=path.join(root,'apps/product-archive/frontend/src/components/product-archive');
const target=path.join(root,'apps/material-management/frontend/src/components/bom');
fs.mkdirSync(target,{recursive:true});
const components=['ProductArchiveBaseBomPage_web.vue','ProductArchiveStandardBomPage_web.vue','ProductArchiveBomCurrentPath_web.vue','ProductArchiveBomStructureSidebar_web.vue','ProductArchiveTableFilterMenu_web.vue','floatingLayerDirective.js','ProductArchiveWorkspaceContext_web.js'];
let roots=new Set();
for(const name of components){const s=fs.readFileSync(path.join(source,name),'utf8');fs.writeFileSync(path.join(target,name),s.replaceAll('/api/product-archive/','/api/material-management/'));for(const m of s.matchAll(/context\.(\w+)/g))roots.add(m[1]);}
const workspace=parseSfc(fs.readFileSync(path.join(source,'ProductArchiveWorkspace_web.vue'),'utf8')).descriptor;
const settings=parseSfc(fs.readFileSync(path.join(source,'ProductArchiveSystemSettingsPage_web.vue'),'utf8')).descriptor;
function findTemplates(template,predicate){const result=[];const visit=n=>{if(n.type===1&&predicate(n)){result.push(n.loc.source);return;}for(const c of n.children||[])visit(c);};visit(baseParse(template));return result.join('\n');}
const condition=n=>n.props.filter(p=>p.type===7&&['if','else-if'].includes(p.name)).map(p=>p.exp?.content||'').join(' ');
const settingsTemplate=findTemplates(settings.template.content,n=>/^(baseBomMaintenanceSettingsVisible|bomGroupSettingsVisible)$/.test(condition(n)));
const dialogsTemplate=findTemplates(workspace.template.content,n=>/^(baseBomMaintenanceSourcePicker.open|bomGroupSourcePicker.open|productBomCombinationOpen)$/.test(condition(n)));
const iconImport='import {Check,Copy,Edit3,GripVertical,Loader2,Package,Plus,RotateCcw,Save,Search,ShieldCheck,Trash2,UserRound,X,ChevronDown,ChevronRight,ChevronUp,Filter,AlertTriangle,ArrowRight,Boxes,Minus,Users,Building2} from "@lucide/vue";';
const allIcons=['Check','Copy','Edit3','GripVertical','Loader2','Package','Plus','RotateCcw','Save','Search','ShieldCheck','Trash2','UserRound','X','ChevronDown','ChevronRight','ChevronUp','Filter','AlertTriangle','ArrowRight','Boxes','Minus','Users','Building2'];
for(const [name,template] of [['BomSettings.vue',settingsTemplate],['BomDialogs.vue',dialogsTemplate]]){
 const code=compile(template,{prefixIdentifiers:true}).code;for(const m of code.matchAll(/_ctx\.(\w+)/g))roots.add(m[1]);
 const script=`<script>\nimport {backdropDismiss as vBackdropDismiss} from '@platform-ui/backdrop-dismiss.js';\nimport {vFloatingLayer} from './floatingLayerDirective';\nimport {useProductArchiveWorkspaceContext} from './ProductArchiveWorkspaceContext_web';\n${iconImport}\nexport default {directives:{backdropDismiss:vBackdropDismiss,floatingLayer:vFloatingLayer},components:{${allIcons.join(',')}},setup(){return useProductArchiveWorkspaceContext();}};\n</script>\n`;
 fs.writeFileSync(path.join(target,name),script+'<template>\n'+template+'\n</template>\n');
}
const s=workspace.scriptSetup?.content||workspace.script.content;
const ast=parse(s,{sourceType:'module'});
const definitions=new Map();const imports=new Map();
for(const n of ast.program.body){
 if(n.type==='FunctionDeclaration')definitions.set(n.id.name,{node:n,text:s.slice(n.start,n.end)});
 if(n.type==='VariableDeclaration')for(const d of n.declarations)if(d.id.type==='Identifier')definitions.set(d.id.name,{node:d,text:n.kind+' '+s.slice(d.start,d.end)+';'});
 if(n.type==='ImportDeclaration')for(const d of n.specifiers)imports.set(d.local.name,{node:n,specifier:d});
}
const overrides=new Set(`productDrawerTitle baseBomView products productCategoryRows productListLoading canManageBaseBomManagement productFieldPermissions requestNavigationWithDiscard notify askConfirm floatingLayerBinding getProduct loadProductDetail applyProductBomBindingResponse mergeProductDetailRow mergeHistoryRows setBaseBomDraftDirty openOverlayProductDrawerFromBaseBom openProductDrawerBomTab openOverlayProductDrawerBomTab archiveEndpoint permissionDepartments permissionEmployees permissionOrgRevision loadPermissionDirectory ensureProductBomEditMode ensureProductBomCombinationEditMode selectedProduct overlayProduct selectedProductId selectedProductBomCombinationGroupId overlayProductBomCombinationGroupId currentProductBomCombinationGroupOptions overlayProductBomCombinationGroupOptions activeModule systemSettingsView bomManagementSettingsView selectedProductBomRows currentProductBomRows openProductBomBind openProductBomImport openProductBomCreate saveProductBomQuantity requestUnbindProductBom archiveSaving productEditing snapshotForm setReactive formatApiError formatShortDateTime baseBomMaterialChange applyBaseBomMaterialChange openProductBomMaterialDetail pendingBaseBomMaterialDetail`.split(/\s+/));
function refs(node){const result=new Set();function visit(n,parent,key){if(!n||typeof n!=='object')return;if(n.type==='Identifier'){
 if((parent?.type==='MemberExpression'||parent?.type==='OptionalMemberExpression')&&key==='property'&&!parent.computed)return;
 if((parent?.type==='ObjectProperty'||parent?.type==='ObjectMethod')&&key==='key'&&!parent.computed)return;
 if(key==='id')return;
 result.add(n.name);
 }for(const [k,v]of Object.entries(n)){if(['loc','start','end','extra','comments'].includes(k))continue;if(Array.isArray(v))for(const x of v)visit(x,n,k);else if(v&&typeof v==='object')visit(v,n,k);}}visit(node);return result;}
const selected=new Set(),usedOverrides=new Set(),usedImports=new Set(),missing=new Set();
function add(name){if(selected.has(name)||usedOverrides.has(name)||usedImports.has(name))return;if(overrides.has(name)){usedOverrides.add(name);return;}if(imports.has(name)){usedImports.add(name);return;}if(!definitions.has(name)){missing.add(name);return;}selected.add(name);for(const ref of refs(definitions.get(name).node))if(definitions.has(ref)||imports.has(ref)||overrides.has(ref))add(ref);}
for(const name of [...roots,'loadBaseBomMaintenanceSettings','loadBomGroupSettings','baseBomMaintenanceDirty','bomGroupDirty','productBomCombinationDirty','discardBaseBomMaintenanceSettingsChanges','discardBomGroupSettingsChanges'])add(name);
const importLines=[];for(const name of usedImports){const {node,specifier}=imports.get(name);if(node.source.value==='vue'||node.source.value==='@lucide/vue'||node.source.value==='@/api'){const original=specifier.imported?.name;importLines.push(`import {${original===name?name:original+' as '+name}} from ${JSON.stringify(node.source.value)};`);}else console.log('UNRESOLVED IMPORT',name,node.source.value);}
const entries=[...definitions].filter(([name])=>selected.has(name));
console.log('selected',entries.length,'lines',entries.reduce((sum,[,x])=>sum+x.text.split('\n').length,0));console.log('adapters',[...usedOverrides].join(' '));console.log('missing roots',[...missing].join(' '));
fs.writeFileSync(path.join(target,'originalContext.js'),`// Extracted BOM-only workspace behavior. Product and platform boundaries are explicit adapters.\n${importLines.join('\n')}\nexport function createOriginalBomContext(adapters){\nconst {${[...usedOverrides].join(',')}}=adapters;\n${entries.map(([,x])=>x.text).join('\n\n')}\nreturn {${[...selected,...usedOverrides].join(',')}};\n}\n`);
fs.writeFileSync(path.join(target,'context-extraction.json'),JSON.stringify({adapters:[...usedOverrides],missing:[...missing],imports:[...usedImports],roots:[...roots]},null,2)+'\n');
