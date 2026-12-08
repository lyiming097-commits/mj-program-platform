// Desktop customer screens share the server's effective identities. The raw
// historical assignments are never used as a fallback for empty participants.
export function ownerFirstParticipants(names = [], owner = '') {
  return [...new Set([owner, ...(Array.isArray(names) ? names : [])].filter(Boolean))];
}

export function mergeOwnerParticipants(names, previousOwner, nextOwner, removed = new Set()) {
  const retained = [...(Array.isArray(names) ? names : [])];
  if (previousOwner && !removed.has(previousOwner)) retained.push(previousOwner);
  return ownerFirstParticipants(retained, nextOwner);
}

export function currentCustomer(item) {
  if (!item) return item;
  const current = item.currentPersonnel;
  if (current) {
    return {
      ...item, owner: current.owner || '', ownerUserId: current.ownerUserId || '',
      participants: [...(current.participants || [])], participantUserIds: [...(current.participantUserIds || [])],
      ...(!current.ownerUserId ? { department: '', departmentId: '', departments: [] } : {}),
    };
  }
  return {
    ...item, owner: item.ownerUserId ? (item.owner || '') : '',
    participants: currentCustomerParticipants(item),
  };
}

export function currentCustomerParticipants(item) {
  if (item?.currentPersonnel) return [...(item.currentPersonnel.participants || [])];
  return (item?.participants || []).filter((name, index) => name && item?.participantUserIds?.[index]);
}

export function customerOwnerLabel(item) {
  const current = item?.currentPersonnel;
  if (current?.ownerStatus === 'pending_handover') return '待交接';
  return current?.owner || (item?.ownerUserId ? item.owner : '') || '未分配';
}
