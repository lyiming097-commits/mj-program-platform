<script setup>
import { onMounted, ref } from 'vue';
import { apiGet } from '@/api';
import { loadLoginSession, saveLoginSession } from '@/session';
import { validateOrRecoverLoginSession } from '@/features/dingTalkSessionRecovery';
const error = ref('');
const loading = ref(true);
const needsLogin = ref(false);
const loginPath = `/auth/?returnTo=${encodeURIComponent(location.pathname + location.search)}`;
async function resolve() {
  loading.value = true; error.value = '';
  try {
    const { session } = await validateOrRecoverLoginSession(loadLoginSession());
    saveLoginSession(session);
    const params = new URLSearchParams(location.search);
    const old = new URL(params.get('legacyPath') || '/after-sales/', location.origin);
    if (old.origin !== location.origin || !/^\/after-sales(?:\/|$)/.test(old.pathname)) throw new Error('旧链接格式无效');
    const query = old.searchParams;
    const identifiers = [['presalesTaskId','task'],['taskId','task'],['ticketId','ticket'],['sourceNodeId','node'],['overviewProjectId','project'],['projectId','project']].filter(([key]) => query.has(key));
    if (!identifiers.length) {
      if ([...query.keys()].some(key => /(?:Id|Ids)$/.test(key))) throw new Error('此旧记录链接暂无法自动定位，请从迈杰服务首页查询');
      const pages = new Set(['presales','midsales','aftersales','collaboration','settlements','team','rewards']);
      const page = old.pathname.split('/')[2];
      if (old.pathname !== '/after-sales/' && !pages.has(page)) throw new Error('此旧页面暂无对应入口，请从迈杰服务首页进入');
      location.replace(pages.has(page) ? `/after-sales-2/${page}/` : '/after-sales-2/'); return;
    }
    const [key, kind] = identifiers[0];
    const result = await apiGet(`/api/after-sales-2/legacy/resolve?${new URLSearchParams({kind,id:query.get(key)})}`);
    let resolvedPath = result.path;
    if (old.pathname.replace(/\/$/,'') === '/after-sales/settlements' && ['project','node'].includes(kind)) {
      const mapped = new URLSearchParams({projectId:String(result.projectId)});
      if (kind === 'node') mapped.set('sourceNodeId',String(result.targetId));
      resolvedPath = `/after-sales-2/settlements/?${mapped}`;
    }
    const target = new URL(resolvedPath, location.origin);
    if (target.origin !== location.origin || !target.pathname.startsWith('/after-sales-2/')) throw new Error('返回的新链接无效');
    for (const key of ['nodeKey','roundId']) if (query.has(key)) target.searchParams.set(key,query.get(key));
    location.replace(target.pathname + target.search);
  } catch (reason) {
    needsLogin.value = Number(reason?.status) === 401;
    error.value = needsLogin.value ? '请先登录，再打开此旧链接' : reason?.message || '暂时无法定位旧记录，请重试';
  } finally { loading.value = false; }
}
onMounted(resolve);
</script>
<template>
  <main class="as-admin-workspace">
    <section class="as-no-access" aria-labelledby="legacy-title">
      <h1 id="legacy-title">迈杰服务</h1>
      <p v-if="loading" role="status">正在核验权限并定位旧记录…</p>
      <template v-else><p role="alert">{{ error }}</p><a v-if="needsLogin" :href="loginPath">前往登录</a><button v-else type="button" @click="resolve">重新定位</button> <a href="/after-sales-2/">进入迈杰服务首页</a></template>
    </section>
  </main>
</template>
