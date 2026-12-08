// Display-only requests share a lifetime, never the form's submit/busy state.
export function createAssemblyMaterialStatusLoader(read) {
  let current;
  function cancel() {
    current?.controller.abort();
    current = null;
  }
  function enqueue(flight, product, target) {
    if (!flight || flight !== current || target.materialStatus === 'loading') return;
    target.materialStatus = 'loading';
    target.materialStatusError = '';
    flight.queue.push({ product, target, taskVersion: String(product.taskVersion) });
    pump(flight);
  }
  function pump(flight) {
    while (flight === current && flight.active < 3 && flight.queue.length) {
      const { product, target, taskVersion } = flight.queue.shift();
      flight.active++;
      Promise.resolve().then(() => read('assembly/targets/status', {
        ...flight.params, taskProductId: product.id, splitKey: target.splitKey || '',
      }, { signal: flight.controller.signal })).then(({ item }) => {
        if (flight !== current || flight.controller.signal.aborted) return;
        if (String(item?.taskVersion) !== taskVersion || String(product.taskVersion) !== taskVersion) {
          throw new Error('订单已变化，请关闭后重新制作任务单以更新候选。');
        }
        if (!['complete', 'unavailable'].includes(item?.materialStatus)
          || item.taskProductId !== product.id || (item.splitKey || '') !== (target.splitKey || '')) {
          throw new Error('物料状态响应无效，请重试。');
        }
        Object.assign(target, item, { materialStatusError: '' });
      }).catch(error => {
        if (flight !== current || flight.controller.signal.aborted) return;
        target.materialStatus = 'error';
        target.materialStatusError = error.message || '物料状态读取失败';
      }).finally(() => { flight.active--; pump(flight); });
    }
  }
  return {
    cancel,
    load(products, params) {
      cancel();
      const flight = current = { controller: new AbortController(), params, products, queue: [], active: 0 };
      for (const product of products) for (const target of product.targets) {
        target.materialStatus = 'not_loaded';
        enqueue(flight, product, target);
      }
    },
    retry(productId, splitKey = '') {
      const product = current?.products?.find(p => p.id === productId);
      const target = product?.targets.find(t => (t.splitKey || '') === splitKey);
      if (target) enqueue(current, product, target);
    },
  };
}
