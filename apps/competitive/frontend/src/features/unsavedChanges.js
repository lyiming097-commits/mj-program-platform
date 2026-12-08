export function stableSnapshot(value) {
  return JSON.stringify(value, (_key, item) => {
    if (item && typeof item === "object" && !Array.isArray(item)) {
      return Object.keys(item).sort().reduce((result, key) => {
        result[key] = item[key];
        return result;
      }, {});
    }
    return item;
  });
}

export function fileSnapshot(file) {
  return {
    name: file?.name || "",
    type: file?.type || "",
    size: Number(file?.size || 0),
    lastModified: Number(file?.lastModified || 0),
  };
}
