import { computed, watch } from 'vue';

// Shared draft operations for assembly compilation.
export function useAssemblySheetFields(props, prototypeLayout = () => false) {
  // Existing document values, and every explicit edit (including clearing), win.
  const arrivalTouched = new WeakSet(props.draft.lines);
  const arrivalEdited = line => { if (line) arrivalTouched.add(line); };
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
  watch(() => [props.busy, ...lines.value.map(target => [target.key, target.arrivalDate, target.materialStatus])], () => {
    if (props.busy) return;
    for (const target of lines.value) {
      const line = chosen(target);
      if (line && !arrivalTouched.has(line) && !line.arrivalDate
          && target.materialStatus === 'complete' && target.arrivalDate) line.arrivalDate = target.arrivalDate;
    }
  });
  function toggle(target, checked) {
    if (checked) {
      if (chosen(target) || Number(target.available) <= 0) return;
      props.draft.lines.push({
        taskProductId: target.product.id, splitKey: target.splitKey || '', quantity: String(target.available),
        arrivalDate: target.arrivalDate || null,
        dueDate: target.product.requiredDate || (prototypeLayout() ? '' : props.draft.documentDate),
        ...(prototypeLayout() ? { levelPath: '', productionNumber: '', remark: '' } : {}),
      });
    } else props.draft.lines = props.draft.lines.filter(line => line.taskProductId !== target.product.id || line.splitKey !== (target.splitKey || ''));
  }
  return { orders, lines, personOptions, chosen, toggle, arrivalEdited };
}
