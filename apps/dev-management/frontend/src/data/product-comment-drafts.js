const DRAFT_PREFIX = "mj-dev-management.product-comment-draft.v1";

export function createProductCommentDraftStore(storageProvider = () => globalThis.sessionStorage) {
  const drafts = new Map();

  function storageKey(identity, productKey) {
    const session = String(identity || "").trim();
    return session && productKey ? `${DRAFT_PREFIX}:${encodeURIComponent(session)}:${productKey}` : "";
  }

  return {
    load(identity, productKey) {
      const key = storageKey(identity, productKey);
      if (!key) return "";
      if (drafts.has(key)) return drafts.get(key);
      try {
        const value = storageProvider()?.getItem(key) || "";
        if (value) drafts.set(key, value);
        return value;
      } catch {
        return "";
      }
    },
    save(identity, productKey, value) {
      const key = storageKey(identity, productKey);
      if (!key) return;
      if (value) drafts.set(key, value);
      else drafts.delete(key);
      try {
        const storage = storageProvider();
        if (value) storage?.setItem(key, value);
        else storage?.removeItem(key);
      } catch {
        // Keep the in-memory draft if browser storage is unavailable.
      }
    },
  };
}
