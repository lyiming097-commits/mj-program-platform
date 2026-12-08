/** Read only explicit messages for the selected node. */
export function nodeChatRecords(task, nodeId) {
  return (task.activity || [])
    .filter(record => record.type === 'node-chat' && (record.nodeId || record.stepId) === nodeId)
    .slice()
    .sort((a, b) => String(a.time || '').localeCompare(String(b.time || '')));
}

export function taskFlowChatRecords(detail, nodeId) {
  return (detail?.taskFlow?.records?.[nodeId] || []).filter(record =>
    record.nodeId === nodeId
    && (record.kind === 'chat' || (record.kind === 'note' && !Object.keys(record.resultObject || {}).length))
    && (String(record.note || '').trim() || record.attachments?.length));
}
