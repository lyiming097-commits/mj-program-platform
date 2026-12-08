import { useMediaQuery } from '@vueuse/core'

export function isNamedCategory(name) {
  const value = String(name || '').trim()
  return Boolean(value && value !== '默认分类' && value !== '未分类')
}

export function displayCategoryPath(path) {
  if (!Array.isArray(path)) return []
  const hidden = path.findIndex(name => !isNamedCategory(name))
  return hidden < 0 ? path : path.slice(0, hidden)
}

export function categoryDisplayName(name, path) {
  return isNamedCategory(name) ? name : displayCategoryPath(path).at(-1) || '未分类'
}

export function storefrontCategoryTree(nodes, depth = 1) {
  return (nodes || [])
    .filter(node => isNamedCategory(node.name) && (Number(node.product_count) > 0 || (depth < 4 && node.product_count == null)))
    .map(node => ({ ...node, children: storefrontCategoryTree(node.children, depth + 1) }))
}

export function useDesktopCategoryControls() {
  return useMediaQuery('(min-width: 768px)')
}

// The cable catalog historically stops at level two. Expose its deeper
// branches on desktop when the archive actually supplies a fourth level.
export function hideCableSeries(domain, desktop) {
  if (String(domain?.name || '').trim() !== '教室线材') return false
  return !desktop || !(domain.children || []).some(second =>
    (second.children || []).some(third => third.children?.length))
}
