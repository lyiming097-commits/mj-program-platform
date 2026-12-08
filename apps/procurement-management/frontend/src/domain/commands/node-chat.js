import { log, requireValue, taskFor } from '../command-helpers.js';

export function saveNodeRecord(state, payload) {
  const task = taskFor(state, payload.taskId);
  // Other procurement nodes show observations or closeout records, without a composer.
  requireValue(payload.nodeId === 'purchase' && task.receivedAt, '当前节点不能登记聊天内容。');
  const text = String(payload.text || '').trim();
  const files = (payload.files || []).map(file => ({ name: String(file.name || '').trim(), size: Number(file.size) || 0, type: String(file.type || '') }));
  requireValue(files.every(file => file.name), '附件名称不能为空。');
  requireValue(text || files.length, '请填写聊天内容或选择附件。', 'text');
  const body = [text, files.length ? `附件：${files.map(file => file.name).join('、')}` : ''].filter(Boolean).join('\n');
  log(task, state, body, { stepId: payload.nodeId, type: 'node-chat', files });
  return { taskId: task.id, recordId: task.activity[0].id };
}
