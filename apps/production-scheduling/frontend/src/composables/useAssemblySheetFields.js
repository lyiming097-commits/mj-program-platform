import { computed, watch } from 'vue';

// Shared draft operations keep the desktop and existing mobile forms consistent.
export function useAssemblySheetFields(props, prototypeLayout = () => false) {
  const orders = computed(() => [...new Map(props.targets.map(product => [product.taskId, {
    value: product.taskId, label: product.orderNumber + ' · ' + product.orderName,
  }])).values()]);
  const lines = computed(() => props.targets.filter(product => product.taskId === props.draft.taskId)
    .flatMap(product => product.targets.map(target => ({ ...target, product, key: JSON.stringify([product.id, target.splitKey]) }))));
  const personOptions = computed(() => props.people.map(person => ({
    value: person.userId, label: person.name,
    searchText: [person.userId, person.pinyin, person.pinyinInitials].filter(Boolean).join(' '),
  })));
  watch(() => props.draft.taskId, (next, previous) => {
    if (next === previous || !(prototypeLayout() ? next : previous)) return;
    props.draft.lines = [];
    const product = props.targets.find(row => row.taskId === next);
    props.draft.contractName = product?.orderName || '';
    props.draft.orderNumber = product?.orderNumber || '';
  });
  const chosen = target => props.draft.lines.find(line => line.taskProductId === target.product.id && line.splitKey === (target.splitKey || ''));
  function toggle(target, checked) {
    if (checked) {
      if (chosen(target) || Number(target.available) <= 0) return;
      props.draft.lines.push({
        taskProductId: target.product.id, splitKey: target.splitKey || '', quantity: String(target.available),
        dueDate: target.product.requiredDate || (prototypeLayout() ? '' : props.draft.documentDate),
        ...(prototypeLayout() ? { levelPath: '', arrivalDate: null, productionNumber: '', remark: '' } : {}),
      });
    } else props.draft.lines = props.draft.lines.filter(line => line.taskProductId !== target.product.id || line.splitKey !== (target.splitKey || ''));
  }
  return { orders, lines, personOptions, chosen, toggle };
}
