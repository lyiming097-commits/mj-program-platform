import { ElMessageBox } from 'element-plus'

const DEFAULT_MESSAGE = '当前填写的内容尚未提交，退出后将不会保留。'

/**
 * Keep discard confirmations consistent across nested dialogs and drawers.
 * MessageBox is mounted on body so it cannot be clipped by a dialog/drawer.
 */
export async function confirmDiscardChanges({
  message = DEFAULT_MESSAGE,
  title = '放弃未提交内容？',
} = {}) {
  try {
    await ElMessageBox.confirm(message, title, {
      confirmButtonText: '放弃退出',
      cancelButtonText: '继续编辑',
      distinguishCancelAndClose: true,
      type: 'warning',
      appendTo: document.body,
      customClass: 'unsaved-changes-message-box',
      modalClass: 'unsaved-changes-message-box-modal',
    })
    return true
  } catch {
    return false
  }
}

export function createUnsavedPromptBeforeClose({
  initialValue = '',
  message = DEFAULT_MESSAGE,
  title = '放弃未提交内容？',
} = {}) {
  return async (action, instance, done) => {
    const currentValue = String(instance?.inputValue ?? '')
    if (action === 'confirm' || currentValue === String(initialValue ?? '')) {
      done()
      return
    }
    if (await confirmDiscardChanges({ message, title })) done()
  }
}

export function stableSnapshot(value) {
  return JSON.stringify(value, (_key, item) => {
    if (item && typeof item === 'object' && !Array.isArray(item)) {
      return Object.keys(item).sort().reduce((result, key) => {
        result[key] = item[key]
        return result
      }, {})
    }
    return item
  })
}
