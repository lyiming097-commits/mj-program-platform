<script setup>
import { computed, ref } from 'vue';
import { PlatformUnsavedChangesDialog } from '@platform-ui';
import { useCrmBusinessSettings } from './use-crm-business-settings_web.js';
import './crm-business-settings_web.css';

const { data, draft, error, loading, busy, dirty, reset, load, save } = useCrmBusinessSettings(() => '/api/crm/attendance-rules');
const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
const previewDate = ref(today), holidayYear = ref(Number(today.slice(0, 4)));
const editor = ref(null), editorError = ref(''), confirmReload = ref(false);
const weekdays = ['一', '二', '三', '四', '五', '六', '日'];
const types = { off: '放假', work: '补班' };
const holiday = computed(() => data.value?.holidays?.find(row => row.year === holidayYear.value));
const preview = computed(() => {
  const day = previewDate.value, rule = draft.value;
  if (!day || !rule?.effectiveDate || day < rule.effectiveDate) return '按原排班';
  const override = rule.overrides.find(row => row.date === day);
  if (override) return `公司${types[override.type]}`;
  const notice = data.value?.holidays?.find(row => row.year === Number(day.slice(0, 4)));
  if (notice?.off.includes(day)) return '官方节假日';
  if (notice?.work.includes(day)) return '官方调休补班';
  const weekday = new Date(`${day}T00:00:00Z`).getUTCDay() || 7;
  return rule.workdays.includes(weekday) ? '常规工作日' : '常规休息日';
});

function stopEditing() {
  reset(); editor.value = null; editorError.value = '';
}
function reload() {
  if (dirty.value || editor.value) confirmReload.value = true;
  else void load();
}
function applyOverride() {
  const { original, date, type, note } = editor.value;
  if (!date || date < draft.value.effectiveDate || draft.value.overrides.some(row => row.date === date && date !== original)) {
    editorError.value = '请填写生效日之后且未重复的调整日期';
    return;
  }
  draft.value.overrides = [...draft.value.overrides.filter(row => row.date !== original), { date, type, note: note.trim() }]
    .sort((a, b) => a.date.localeCompare(b.date));
  editor.value = null;
  editorError.value = '';
}
function openOverride(row) {
  editorError.value = '';
  editor.value = row ? { ...row, original: row.date } : { original: '', date: previewDate.value || today, type: 'off', note: '' };
}
async function commit() {
  if (await save()) stopEditing();
}

defineExpose({ hasPendingChanges: () => dirty.value || Boolean(editor.value), isBusy: () => busy.value });
void load();
</script>

<template>
  <section class="crm-business-settings crm-company-attendance" aria-label="考勤规则" :aria-busy="busy">
    <header class="settings-panel settings-row">
      <h2 class="settings-heading">考勤规则</h2>
      <span v-if="loading" role="status" class="settings-muted">读取中…</span>
      <div class="settings-actions">
        <button class="settings-button" type="button" :disabled="busy" @click="reload">重新读取</button>
        <template v-if="data">
          <button class="settings-button" type="button" :disabled="busy || (!dirty && !editor)" @click="stopEditing">放弃修改</button>
          <button class="settings-button is-primary" type="button" :disabled="busy || !dirty || Boolean(editor)" @click="commit">保存</button>
        </template>
      </div>
    </header>
    <p v-if="error" class="settings-error" role="alert">{{ error }}</p>
    <template v-if="draft">
      <fieldset class="settings-panel settings-row" :disabled="busy">
        <div class="settings-row" role="group" aria-label="常规工作日">
          <h3 class="settings-subheading">常规工作日</h3>
          <label v-for="(weekday, index) in weekdays" :key="weekday" class="settings-field">
            <input v-model="draft.workdays" type="checkbox" :value="index + 1" :aria-label="`星期${weekday}`">{{ weekday }}
          </label>
        </div>
        <div class="settings-row" role="group" aria-label="上下班时间">
          <label class="settings-field">上班 <input v-model="draft.start" class="settings-input" type="time" aria-label="上班时间"></label>
          <label class="settings-field">下班 <input v-model="draft.end" class="settings-input" type="time" aria-label="下班时间"></label>
          <label class="settings-field">生效日期 <input v-model="draft.effectiveDate" class="settings-input" type="date"></label>
        </div>
      </fieldset>
      <section class="settings-panel">
        <div class="settings-row">
          <h3 class="settings-subheading">公司放假与补班</h3>
          <button type="button" class="settings-button" :disabled="busy || !draft.effectiveDate" aria-label="新增公司放假或补班" @click="openOverride()">新增</button>
          <label class="settings-field">日期预览 <input v-model="previewDate" class="settings-input" type="date"></label>
          <output aria-live="polite">{{ preview }}</output>
        </div>
        <form v-if="editor" class="settings-row mt-3" @submit.prevent="applyOverride">
          <input v-model="editor.date" class="settings-input" type="date" aria-label="调整日期" required>
          <select v-model="editor.type" class="settings-input" aria-label="调整类型"><option value="off">放假</option><option value="work">补班</option></select>
          <input v-model="editor.note" class="settings-input" maxlength="200" placeholder="备注（可选）" aria-label="调整备注">
          <button class="settings-button is-primary" type="submit">{{ editor.original ? '确认修改' : '添加' }}</button>
          <button class="settings-button" type="button" @click="editor = null">取消</button>
          <span v-if="editorError" role="alert" class="settings-error">{{ editorError }}</span>
        </form>
        <ul v-if="draft.overrides.length" class="mt-2 divide-y divide-slate-100" aria-label="公司调整列表">
          <li v-for="row in draft.overrides" :key="row.date" class="settings-row py-1.5">
            <time :datetime="row.date">{{ row.date }}</time><span>{{ types[row.type] }}</span><span class="settings-muted">{{ row.note }}</span>
            <div class="settings-actions">
              <button class="settings-button" type="button" :aria-label="`编辑 ${row.date}`" :disabled="busy" @click="openOverride(row)">编辑</button>
              <button class="settings-button" type="button" :aria-label="`删除 ${row.date}`" :disabled="busy" @click="draft.overrides = draft.overrides.filter(item => item.date !== row.date)">删除</button>
            </div>
          </li>
        </ul>
        <p v-else class="settings-muted mt-2">暂无公司调整</p>
      </section>
      <section class="settings-panel settings-row">
          <h3 class="settings-subheading">官方节假日与调休</h3>
          <select v-model="holidayYear" class="settings-input" aria-label="官方节假日年份">
            <option v-for="year in [...new Set([Number(today.slice(0, 4)), ...(data.holidays || []).map(row => row.year)])].sort((a, b) => a - b)" :key="year" :value="year">{{ year }}年</option>
          </select>
          <a v-if="holiday" :href="holiday.url" target="_blank" rel="noopener noreferrer" class="text-blue-700 underline">官方来源</a>
          <span v-else class="settings-muted">该年暂无官方数据</span>
        <details v-if="holiday">
          <summary class="cursor-pointer text-blue-700">放假 {{ holiday.off.length }} 天 · 补班 {{ holiday.work.length }} 天</summary>
          <p>放假 {{ holiday.off.join('、') }}</p><p>补班 {{ holiday.work.join('、') }}</p>
        </details>
      </section>
      <section class="settings-panel">
        <h3 class="settings-subheading">考勤判定</h3>
        <ul class="mt-1 list-disc pl-5 text-slate-600">
          <li>从生效日起依次采用公司放假或补班、官方节假日或调休、常规工作日。</li>
          <li>应出勤日按北京时间核对最早上班卡和最晚下班卡。请假覆盖相应时点时免查打卡。</li>
          <li>当天有打卡记录才检查缺卡。生效前按原排班和考勤规则判断。</li>
        </ul>
      </section>
    </template>
    <PlatformUnsavedChangesDialog :open="confirmReload" @cancel="confirmReload = false" @confirm="confirmReload = false; stopEditing(); load()" />
  </section>
</template>

<style scoped>
.crm-company-attendance { padding-inline: 12px; }
.crm-company-attendance .settings-panel { margin: 0; padding: 7px 0; border: 0; border-bottom: 1px solid #dce4ec; border-radius: 0; background: transparent; }
.crm-company-attendance .settings-panel:last-of-type { border-bottom: 0; }
.crm-company-attendance .settings-button, .crm-company-attendance .settings-input { min-height: 28px; font-size: 12px; }
</style>
