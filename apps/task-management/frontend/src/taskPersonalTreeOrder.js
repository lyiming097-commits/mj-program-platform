import { isPersonalFallbackRole, personalFallbackNames } from "./taskPersonalFallback.js";

// Apply after draft insertion as well as saved-node sorting. Generated inboxes
// follow ordinary siblings, with the existing incoming inbox still last.
export function pinIncomingFallbackLast(node) {
  if (!Array.isArray(node?.children)) return node;
  const ordinary = [], incoming = [];
  for (const child of node.children) {
    pinIncomingFallbackLast(child);
    ((isPersonalFallbackRole(child.timelineDefaultRole) || child.timelineMemoRoot) && !child.timelineContentTaskId
      ? incoming : ordinary).push(child);
  }
  const roles = [...Object.keys(personalFallbackNames), "memo"];
  incoming.sort((a, b) => roles.indexOf(a.timelineDefaultRole) - roles.indexOf(b.timelineDefaultRole));
  node.children = [...ordinary, ...incoming];
  return node;
}
