<template>
  <div class="price-password-page" v-loading="loading">
    <header class="page-head">
      <div>
        <span class="eyebrow">商城设置</span>
        <h1><KeyRound :size="22" aria-hidden="true" />密码设置</h1>
        <p>管理商城价格显示设置的访问密码。保存后可在本页直接查看。</p>
      </div>
      <span class="password-status" :class="{ configured }" role="status">
        <ShieldCheck v-if="configured" :size="16" aria-hidden="true" />
        <ShieldAlert v-else :size="16" aria-hidden="true" />
        {{ configured ? '已设置' : '未设置' }}
      </span>
    </header>

    <form class="password-form" data-ai-form="mall.price-password" @submit.prevent="savePassword">
      <div class="form-heading">
        <h2>{{ configured ? '更新访问密码' : '设置访问密码' }}</h2>
        <p>用户验证成功后一小时内可进入价格设置；超过一小时需要重新输入密码。</p>
      </div>

      <label for="mall-price-password">访问密码</label>
      <el-input
        id="mall-price-password"
        v-model="form.password"
        type="text"
        autocomplete="off"
        maxlength="64"
        placeholder="请输入 6 至 64 个字符"
        data-ai-field="mall.price-password.value"
      />

      <p v-if="configured && !passwordAvailable" class="form-notice" role="status">
        当前密码由旧版本设置，无法直接显示；重新保存一次后即可查看。
      </p>

      <p v-if="errorMessage" class="form-error" role="alert">{{ errorMessage }}</p>

      <div class="form-actions">
        <el-button
          native-type="submit"
          type="primary"
          :loading="saving"
          data-ai-action="mall.price-password.save"
        >保存密码</el-button>
      </div>
    </form>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { KeyRound, ShieldAlert, ShieldCheck } from 'lucide-vue-next'
import api from '../api'

const loading = ref(false)
const saving = ref(false)
const configured = ref(false)
const passwordAvailable = ref(false)
const errorMessage = ref('')
const form = reactive({ password: '' })

async function loadStatus() {
  loading.value = true
  try {
    const response = await api.get('/mall-price-password-setting')
    configured.value = Boolean(response.data?.configured)
    passwordAvailable.value = Boolean(response.data?.password_available)
    form.password = String(response.data?.password || '')
  } finally {
    loading.value = false
  }
}

async function savePassword() {
  errorMessage.value = ''
  if (form.password.length < 6 || form.password.length > 64) {
    errorMessage.value = '密码长度须为 6 至 64 个字符。'
    return
  }
  saving.value = true
  try {
    const response = await api.put('/mall-price-password-setting', { password: form.password })
    configured.value = Boolean(response.data?.configured)
    passwordAvailable.value = Boolean(response.data?.password_available)
    form.password = String(response.data?.password || form.password)
    ElMessage.success(response.message || '访问密码已保存')
  } catch {
    errorMessage.value = '密码保存失败，请稍后重试。'
  } finally {
    saving.value = false
  }
}

onMounted(loadStatus)
</script>

<style scoped>
.price-password-page {
  width: min(860px, 100%);
  box-sizing: border-box;
  margin: 0 auto;
  padding: 18px 10px 40px;
  color: #0f172a;
}

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  padding-bottom: 22px;
  border-bottom: 1px solid #cbd5e1;
}

.eyebrow {
  color: #2563eb;
  font-size: 12px;
  font-weight: 700;
}

.page-head h1 {
  display: flex;
  align-items: center;
  gap: 9px;
  margin: 7px 0 8px;
  font-size: 25px;
  line-height: 1.2;
}

.page-head p,
.form-heading p {
  margin: 0;
  color: #64748b;
  font-size: 13px;
  line-height: 1.65;
}

.password-status {
  display: inline-flex;
  min-height: 32px;
  flex: 0 0 auto;
  align-items: center;
  gap: 6px;
  border: 1px solid #f59e0b;
  border-radius: 6px;
  background: #fffbeb;
  padding: 0 10px;
  color: #92400e;
  font-size: 13px;
  font-weight: 650;
}

.password-status.configured {
  border-color: #86efac;
  background: #f0fdf4;
  color: #166534;
}

.password-form {
  display: grid;
  grid-template-columns: 150px minmax(0, 420px);
  align-items: center;
  gap: 14px 20px;
  padding-top: 28px;
}

.form-heading,
.form-actions,
.form-error,
.form-notice {
  grid-column: 1 / -1;
}

.form-heading {
  margin-bottom: 6px;
}

.form-heading h2 {
  margin: 0 0 6px;
  font-size: 17px;
}

.password-form > label {
  color: #334155;
  font-size: 13px;
  font-weight: 650;
}

.form-error {
  margin: 0;
  color: #b42318;
  font-size: 13px;
}

.form-notice {
  margin: 0;
  color: #92400e;
  font-size: 13px;
}

.form-actions {
  display: flex;
  justify-content: flex-start;
  padding: 6px 0 0 170px;
}

@media (max-width: 640px) {
  .page-head {
    flex-direction: column;
  }

  .password-form {
    grid-template-columns: 1fr;
  }

  .form-heading,
  .form-actions,
  .form-error,
  .form-notice {
    grid-column: auto;
  }

  .form-actions {
    padding-left: 0;
  }
}
</style>
