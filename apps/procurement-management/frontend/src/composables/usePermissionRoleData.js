import { computed, shallowRef } from 'vue';
import { apiGet, apiPost, apiPut } from '@/api';

const ADMIN_RULES = '/api/procurement-management/permissions';
const BUSINESS_RULES = '/api/procurement-management/access/rules';

// Keep saved rule sets and their independent revisions for the current settings visit.
// Switching a role reads a snapshot; explicit reload and save still use the server.
export function usePermissionRoleData() {
  const admin = shallowRef(null);
  const business = shallowRef(null);
  const allRules = computed(() => [...(admin.value?.items || []), ...(business.value?.items || [])]);

  function snapshotFor(role) {
    return (role ? business : admin).value;
  }

  async function load(role, includeAllRoles) {
    const [current, directory, other] = await Promise.all([
      apiGet(role ? BUSINESS_RULES : ADMIN_RULES),
      apiGet(role ? '/api/procurement-management/access/directory' : `${ADMIN_RULES}/directory`),
      includeAllRoles ? apiGet(role ? ADMIN_RULES : BUSINESS_RULES) : null,
    ]);
    (role ? business : admin).value = current;
    if (includeAllRoles) (role ? admin : business).value = other;
    return directory;
  }

  async function save(role, items, { revision, orgRevision }) {
    const previous = snapshotFor(role);
    if (role && (!(Number(previous?.permissionsVersion) >= 3) ||
      previous.items?.some(rule => !['supervisor', 'purchaser', 'finance'].includes(rule.role)))) {
      throw new Error('后端尚未更新为三级权限，暂不能保存业务角色。请配套发布后刷新再保存。');
    }
    const fields = rule => ({
      role: rule.role, scopeType: rule.scopeType, targetId: rule.targetId,
      targetName: rule.targetName, sortOrder: rule.sortOrder,
    });
    const payload = role ? [
      ...(previous.items || []).filter(rule => rule.role !== role).map(fields),
      ...items.map(rule => fields({ ...rule, role })),
    ] : items;
    const result = await (role ? apiPut : apiPost)(role ? BUSINESS_RULES : ADMIN_RULES, {
      items: payload, revision, orgRevision,
    });
    const saved = {
      ...previous, ...result,
      items: Array.isArray(result?.items) ? result.items : payload,
      revision: result?.revision || revision,
      orgRevision: result?.orgRevision || orgRevision,
    };
    (role ? business : admin).value = saved;
    return saved;
  }

  return { allRules, snapshotFor, load, save };
}
