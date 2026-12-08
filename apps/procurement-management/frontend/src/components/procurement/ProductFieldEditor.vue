<script setup>
import { ref } from 'vue';
import { PlatformSelect } from '@platform-ui';
import FormField from './FormField.vue';
import LocalFileField from './LocalFileField.vue';
import { customFields,productFieldLabels } from '../../domain/product-details.js';
defineProps({draft:Object,errors:Object});
const confirmation=ref(false),attachment=ref('');
</script>
<template>
 <h3>{{draft.name}} · {{productFieldLabels[draft.field]}}</h3>
 <FormField v-if="draft.field==='brand'" label="品牌属性"><PlatformSelect v-validation-field="{ key: 'ownProduct', value: draft.ownProduct?'own':'purchased' }" :model-value="draft.ownProduct?'own':'purchased'" :options="[{value:'own',label:'自有'},{value:'purchased',label:'外购'}]" @update:model-value="draft.ownProduct=$event==='own'" aria-label="品牌属性"/></FormField>
 <template v-else-if="draft.field==='due'"><FormField label="交期" :error="errors.due"><input v-validation-field="{ key: 'due', value: draft.due }" v-model="draft.due" type="date"/></FormField><FormField label="急缓状态" :error="errors.urgentStatus"><PlatformSelect v-validation-field="{ key: 'urgentStatus', value: draft.urgentStatus }" v-model="draft.urgentStatus" :options="['不急','急'].map(value=>({value,label:value}))" aria-label="急缓状态"/></FormField></template>
 <template v-else-if="draft.field==='custom'">
  <template v-if="confirmation"><h4>客户确认附件</h4><LocalFileField v-validation-field="{ key: ['custom','confirmFiles'].join('.'), value: draft.custom.confirmFiles }" v-model="draft.custom.confirmFiles" label="客户确认附件" upload-label="上传客户确认附件"/><h4>说明</h4><p>请上传客户确认定制内容的聊天截图、确认单、签字文件或邮件等附件。</p><button type="button" class="pm-button" @click="confirmation=false">返回定制内容</button></template>
  <template v-else><FormField label="标准属性" :error="errors.custom||errors.mode"><PlatformSelect v-validation-field="{ key: 'mode', value: draft.mode }" v-model="draft.mode" :options="[{value:'standard',label:'标准'},{value:'custom',label:'定制'}]" aria-label="标准属性"/></FormField><p>选择“标准”后可直接保存退出；选择“定制”后需要补充下方定制要求。</p><template v-if="draft.mode==='custom'"><div class="pm-form-grid"><FormField v-for="[key,label] in customFields" :key="key" :label="label"><textarea v-validation-field="{ key: ['custom',key].join('.'), value: draft.custom[key] }" v-model="draft.custom[key]" rows="2" :placeholder="'填写'+label"/></FormField></div><LocalFileField v-validation-field="{ key: ['custom','files'].join('.'), value: draft.custom.files }" v-model="draft.custom.files" label="定制内容附件" upload-label="上传附件"/><FormField label="备注"><textarea v-validation-field="{ key: ['custom','notes'].join('.'), value: draft.custom.notes }" v-model="draft.custom.notes" rows="5" placeholder="填写定制要求备注、内部交接说明或后续注意事项。"/></FormField><button type="button" class="pm-button" @click="confirmation=true">客户确认</button></template></template>
 </template>
 <template v-else-if="draft.field==='delivery'"><h4>交付说明</h4><p>{{draft.requirement||'暂无产品描述。'}}</p><dl class="pm-fields-grid"><div><dt>包装要求</dt><dd>{{draft.custom.packaging||'未填写'}}</dd></div><div><dt>验收标准</dt><dd>{{draft.custom.acceptance||'未填写'}}</dd></div></dl><h4>相关附件</h4><p v-if="!draft.custom.files.length">暂无附件</p><button v-for="(file,index) in draft.custom.files" :key="index" type="button" class="pm-link" @click="attachment=typeof file==='string'?file:file.name">{{typeof file==='string'?file:file.name}}</button><section v-if="attachment" class="pm-info-section" aria-label="附件预览"><h4>附件预览</h4><p>附件名称：{{attachment}}</p><p>{{attachment.split('.').at(-1)?.toUpperCase()||'FILE'}}</p><button type="button" class="pm-button" @click="attachment=''">关闭预览</button></section><FormField label="备注内容"><textarea v-validation-field="{ key: 'deliveryRemark', value: draft.deliveryRemark }" v-model="draft.deliveryRemark" rows="4" placeholder="填写交付说明备注、内部交接内容或后续注意事项。"/></FormField></template>
 <FormField v-else label="备注"><textarea v-validation-field="{ key: 'remark', value: draft.remark }" v-model="draft.remark" rows="5" placeholder="填写该产品备注、内部说明或特殊注意事项。"/></FormField>
</template>
