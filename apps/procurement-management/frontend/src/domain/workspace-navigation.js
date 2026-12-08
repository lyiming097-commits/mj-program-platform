import { HOME_VIEWS } from './constants.js';

export const PROCUREMENT_HOME = '/procurement-management/';
export const STANDALONE_WORKSPACES = [
  { id: 'purchasePlan', view: 'plan', kind: 'purchase', label: '到货跟进', path: `${PROCUREMENT_HOME}purchase-plan/`, subtitle: '跟踪普通采购到货、延期、验货及退货处理。' },
  { id: 'outsourcingFollowup', view: 'plan', kind: 'outsource', label: '委外跟进', path: `${PROCUREMENT_HOME}outsourcing/`, subtitle: '跟踪委外合同、加工件回库及延期情况。' },
  { id: 'stock', view: 'stock', label: '库存与备库', path: `${PROCUREMENT_HOME}stock/`, subtitle: '查看库存、缺口与备库需求。' },
];

export function standaloneWorkspace(page) {
  return STANDALONE_WORKSPACES.find(item => item.id === page);
}

export function isListWorkspace(page) {
  return page === 'purchaseTasks' || Boolean(standaloneWorkspace(page));
}

export function workspaceView(page, search) {
  const standalone = standaloneWorkspace(page);
  if (standalone) return standalone.view;
  const view = new URLSearchParams(search).get('view');
  return HOME_VIEWS.some(item => item.id === view) ? view : ('workflow');
}

export function homeViews() {
  return (HOME_VIEWS.filter(item => !STANDALONE_WORKSPACES.some(page => page.view === item.id)));
}

// Keep historical home links compatible with the standalone desktop workspaces.
export function normalizeWorkspaceLocation(path) {
  const url = new URL(path, 'http://procurement.local');
  const pathname = `${url.pathname.replace(/\/+$/, '')}/`;
  const standalone = STANDALONE_WORKSPACES.find(item => item.path === pathname);
  {
    const page = standalone || (pathname === PROCUREMENT_HOME
      ? STANDALONE_WORKSPACES.find(item => item.view === url.searchParams.get('view') && (url.searchParams.get('planKind') === 'outsource' ? item.kind === 'outsource' : item.kind !== 'outsource'))
      : null);
    if (page) {
      url.pathname = page.path;
      url.searchParams.delete('view');
      url.searchParams.delete('planKind');
    }
  }
  return url.pathname + url.search + url.hash;
}
