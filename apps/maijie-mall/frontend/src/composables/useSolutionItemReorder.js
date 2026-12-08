import { nextTick, onMounted, onUnmounted, shallowRef, watch } from 'vue'
import { canReorderSolutionItem } from '../utils/solutionItemSorting.js'

// Only the table scrollport moves; the drawer toolbar and footer stay in place.
const scrollEdge = 48
const scrollStep = 14

export function useSolutionItemReorder({ enabled, roomName, rows, table, rowKey, commit }) {
  const source = shallowRef(null)
  const destination = shallowRef(null)
  const announcement = shallowRef('')
  let keyboard = false
  let keyboardIndex = -1
  let pointer = null
  let scrollFrame = null
  let suppressClick = false
  let clickTimer = null

  const label = row => row?.snapshot_json?.name || row?.product_name || '产品'
  const isCategory = row => Boolean(row?.__row_type)
  const root = () => table.value?.$el
  const scrollport = () => root()?.querySelector('.el-table__body-wrapper .el-scrollbar__wrap')

  function cancel() {
    source.value = null
    destination.value = null
    keyboard = false
    pointer = null
    if (scrollFrame !== null) window.cancelAnimationFrame(scrollFrame)
    scrollFrame = null
  }

  function setDestination(row, position) {
    if (!row || row === source.value) {
      destination.value = null
      return
    }
    const current = destination.value
    if (current && rowKey(current.row) === rowKey(row) && current.position === position) return
    destination.value = { row, position }
  }

  function rowAt(element) {
    const tr = element?.closest?.('.el-table__body tr')
    if (!tr || !root()?.contains(tr)) return null
    const key = tr.querySelector('[data-solution-sort-key]')?.dataset.solutionSortKey
    // Category cells can be spanned or hidden by column preferences.
    return rows.value.find(row => rowKey(row) === key) || rows.value[tr.sectionRowIndex] || null
  }

  function pointDestination(element, clientY) {
    const row = rowAt(element)
    if (!row) return setDestination(null)
    const bounds = element.closest('.el-table__body tr').getBoundingClientRect()
    setDestination(row, isCategory(row) ? 'append' : (clientY < bounds.top + bounds.height / 2 ? 'before' : 'after'))
  }

  function autoScroll() {
    scrollFrame = null
    if (!source.value || keyboard || !pointer) return
    const wrap = scrollport()
    if (wrap) {
      const bounds = wrap.getBoundingClientRect()
      const inside = pointer.x >= bounds.left && pointer.x <= bounds.right && pointer.y >= bounds.top && pointer.y <= bounds.bottom
      if (inside) {
        const distance = pointer.y < bounds.top + scrollEdge ? -scrollStep
          : pointer.y > bounds.bottom - scrollEdge ? scrollStep : 0
        if (distance) {
          wrap.scrollTop += distance
          const element = document.elementFromPoint(pointer.x, pointer.y)
          if (element) pointDestination(element, pointer.y)
        }
      }
    }
    scrollFrame = window.requestAnimationFrame(autoScroll)
  }

  function start(row, event) {
    if (!enabled.value || !canReorderSolutionItem(row)) return event.preventDefault()
    cancel()
    source.value = row
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('application/x-mall-solution-row', rowKey(row))
    event.dataTransfer.setDragImage(event.currentTarget.closest('.item-product'), 20, 20)
    suppressClick = true
    announcement.value = `正在移动${label(row)}`
  }

  function over(event) {
    if (!source.value || keyboard || !enabled.value) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'move'
    pointer = { x: event.clientX, y: event.clientY }
    pointDestination(event.target, event.clientY)
    if (scrollFrame === null) scrollFrame = window.requestAnimationFrame(autoScroll)
  }

  async function place() {
    const item = source.value
    const target = destination.value
    if (!item || !target || !enabled.value) return cancel()
    const changed = commit(item, target.row, target.position)
    cancel()
    announcement.value = changed ? `已移动${label(item)}，顺序将保存到工作草稿` : '位置未改变'
    await nextTick()
    const handle = [...(root()?.querySelectorAll('.solution-item-drag-handle') || [])]
      .find(node => node.dataset.solutionSortKey === rowKey(item))
    handle?.focus({ preventScroll: true })
    handle?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }

  function drop(event) {
    if (!source.value || keyboard) return
    event.preventDefault()
    event.stopPropagation()
    pointDestination(event.target, event.clientY)
    place()
  }

  function end() {
    if (!keyboard) cancel()
    window.clearTimeout(clickTimer)
    clickTimer = window.setTimeout(() => { suppressClick = false }, 100)
  }

  function keydown(row, event) {
    if (!enabled.value) return
    if (event.key === 'Escape') {
      event.preventDefault()
      cancel()
      announcement.value = '已取消移动'
      return
    }
    if (event.key === ' ' || event.key === 'Enter') {
      event.preventDefault()
      if (keyboard && source.value) return place()
      if (!canReorderSolutionItem(row)) return
      cancel()
      source.value = row
      keyboard = true
      keyboardIndex = rows.value.indexOf(row)
      announcement.value = `已选中${label(row)}，按方向键选择位置，回车放置，Esc取消`
      return
    }
    if (!keyboard || !source.value || !['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const direction = event.key === 'ArrowUp' || event.key === 'Home' ? -1 : 1
    let index = event.key === 'Home' ? -1 : event.key === 'End' ? rows.value.length : keyboardIndex
    if (event.key === 'Home' || event.key === 'End') index += -direction
    else index += direction
    while (index >= 0 && index < rows.value.length && (rows.value[index] === source.value || rows.value[index].snapshot_json?.option_component)) index += direction
    const target = rows.value[index]
    if (!target) return
    keyboardIndex = index
    setDestination(target, isCategory(target) ? 'append' : (direction < 0 ? 'before' : 'after'))
    const marker = [...(root()?.querySelectorAll('[data-solution-sort-key]') || [])].find(node => node.dataset.solutionSortKey === rowKey(target))
    marker?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    announcement.value = isCategory(target) ? `放入${target.__category.name}末尾` : `放在${label(target)}${direction < 0 ? '之前' : '之后'}`
  }

  function rowClass(row) {
    const classes = []
    if (source.value === row) classes.push('solution-sort-source')
    if (destination.value && rowKey(destination.value.row) === rowKey(row)) classes.push(`solution-sort-${destination.value.position}`)
    return classes.join(' ')
  }

  function click(event) {
    // Native drag may synthesize a click after dropping onto a product link.
    if (!suppressClick) return
    event.preventDefault()
    event.stopPropagation()
  }

  function escape(event) {
    if (event.key === 'Escape' && source.value) {
      event.preventDefault()
      event.stopPropagation()
      cancel()
      announcement.value = '已取消移动'
    }
  }

  function outside(event) {
    if (source.value && !keyboard && !root()?.contains(event.target)) {
      pointer = null
      destination.value = null
    }
  }

  function blur() {
    cancel()
    end()
  }

  watch([enabled, roomName], ([allowed, room], [, previousRoom]) => {
    if (!allowed || room !== previousRoom) cancel()
  })
  watch(rows, value => { if (source.value && !value.includes(source.value)) cancel() })
  onMounted(() => {
    window.addEventListener('dragend', end)
    window.addEventListener('drop', end)
    window.addEventListener('dragover', outside)
    window.addEventListener('blur', blur)
    window.addEventListener('keydown', escape, true)
  })
  onUnmounted(() => {
    cancel()
    window.clearTimeout(clickTimer)
    window.removeEventListener('dragend', end)
    window.removeEventListener('drop', end)
    window.removeEventListener('dragover', outside)
    window.removeEventListener('blur', blur)
    window.removeEventListener('keydown', escape, true)
  })
  return { source, announcement, start, over, drop, end, keydown, rowClass, click }
}
