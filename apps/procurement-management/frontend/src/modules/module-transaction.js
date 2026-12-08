/** Stage every original storage write until the complete user action succeeds. */
export function createModuleTransaction({ snapshot, restore, commit, readonly, error, busy }) {
  let active = null;
  function rollback(transaction, reason) {
    restore(transaction.before);
    if (reason && !reason.suspended) error(reason.message || String(reason));
  }
  function finish(transaction, value) {
    try {
      if (transaction.failed) rollback(transaction);
      else {
        const after = snapshot(transaction.explicit);
        if (readonly() && JSON.stringify(after.data) !== JSON.stringify(transaction.before.data)) {
          throw new Error('全部账套汇总仅可查看，请先选择具体账套。');
        }
        commit(after, transaction.explicit);
      }
      return value;
    } catch (reason) { rollback(transaction, reason); }
    finally { active = null; busy(false); }
  }
  return {
    get active() { return active; },
    markWrite() { if (active) active.explicit = true; },
    fail() { if (active) active.failed = true; },
    run(fn, receiver, args = []) {
      if (active) return fn.apply(receiver, args);
      const transaction = active = { before: snapshot(true), explicit: false, failed: false };
      try {
        const result = fn.apply(receiver, args);
        if (result && typeof result.then === 'function') {
          busy(true);
          return result.then(value => finish(transaction, value), reason => {
            rollback(transaction, reason); active = null; busy(false);
          });
        }
        return finish(transaction, result);
      } catch (reason) { rollback(transaction, reason); active = null; busy(false); }
    },
  };
}
