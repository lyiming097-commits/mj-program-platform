import { DESKTOP_SETTINGS_GROUPS, resolveSettingsSelection, SETTINGS_MANAGEMENT_PATHS, settingsTabValue } from './settings-navigation.js';

export function changedSettingsTabs(draft, baseline) {
  if (!draft || !baseline) return [];
  return DESKTOP_SETTINGS_GROUPS.flatMap(group => group.tabs)
    .filter(tab => tab.path && JSON.stringify(settingsTabValue(draft, tab.id)) !== JSON.stringify(settingsTabValue(baseline, tab.id)))
    .map(tab => tab.id);
}

// Settings tab changes can keep the current draft during history navigation.
export function isSettingsPresentationNavigation(from, to) {
  
  const previous = new URL(from, 'http://local');
  const next = new URL(to, previous);
  const settingsPaths = ['/procurement-management/settings/', '/procurement-management/settings/procurement/'];
  if (previous.origin !== next.origin || !settingsPaths.includes(previous.pathname) || !settingsPaths.includes(next.pathname)) return false;
  if ([previous, next].some(url => SETTINGS_MANAGEMENT_PATHS[resolveSettingsSelection(url.search).group])) return false;
  for (const params of [previous.searchParams, next.searchParams]) {
    for (const key of ['group', 'tab', 'q']) params.delete(key);
    params.sort();
  }
  return previous.searchParams.toString() === next.searchParams.toString();
}
