// Browser-independent list/navigation helpers; File System Access is optional.
export const MATERIAL_UPLOAD_ACCEPT =
  "image/*,video/*,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.zip";
const EXTENSIONS = /\.(pdf|docx?|xlsx?|pptx?|txt|zip)$/i;
export function materialTypeError(file) {
  return /^(image|video)\//.test(file.type || "") ||
    EXTENSIONS.test(file.name || "")
    ? ""
    : `${file.name} 不支持该文件类型`;
}
export const entryKey = (item) => `${item.kind}:${item.id}`;
export const itemRefs = (items) => items.map(({ kind, id }) => ({ kind, id }));
export function readMaterialLocation(href, identity, collectionId = null, materialArea = null) {
  const params = new URL(href).searchParams;
  if ((materialArea && (params.get("materialTab") || "production") !== materialArea) || params.get("materialProduct") !== identity || (params.get("materialCollection") || "") !== String(collectionId || ""))
    return { folderId: null, search: "", sort: "name-asc" };
  return {
    folderId: /^\d+$/.test(params.get("materialFolder") || "")
      ? Number(params.get("materialFolder"))
      : null,
    search: params.get("materialSearch") || "",
    sort: [
      "name-asc",
      "name-desc",
      "size-asc",
      "size-desc",
      "updatedAt-asc",
      "updatedAt-desc",
    ].includes(params.get("materialSort"))
      ? params.get("materialSort")
      : "name-asc",
  };
}
export function materialLocationUrl(href, identity, state, collectionId = null, materialArea = null) {
  const url = new URL(href);
  url.searchParams.set("materialProduct", identity);
  if (materialArea === "development") url.searchParams.set("materialTab", "development");
  else if (materialArea === "production") url.searchParams.delete("materialTab");
  for (const [param, value] of [
    ["materialCollection", collectionId],
    ["materialFolder", state.folderId],
    ["materialSearch", state.search],
    ["materialSort", state.sort === "name-asc" ? "" : state.sort],
  ]) {
    if (value != null && value !== "") url.searchParams.set(param, value);
    else url.searchParams.delete(param);
  }
  return url;
}
export function materialDescendants(folders, id) {
  const result = new Set(),
    todo = [id];
  while (todo.length) {
    const current = todo.pop();
    if (result.has(current)) continue;
    result.add(current);
    todo.push(
      ...folders.filter((f) => f.parentFolderId === current).map((f) => f.id),
    );
  }
  return result;
}
export function legacyMaterialEntries(snapshot, state) {
  const folders = snapshot.folders || [],
    byId = new Map(folders.map((f) => [f.id, f]));
  const path = (id) => {
    const names = [],
      seen = new Set();
    while (byId.has(id) && !seen.has(id)) {
      seen.add(id);
      const f = byId.get(id);
      names.unshift(f.name);
      id = f.parentFolderId;
    }
    return names;
  };
  const included = materialDescendants(folders, state.folderId);
  const matches = (entry) =>
    (state.search
      ? state.folderId == null || included.has(entry.parentFolderId)
      : (entry.parentFolderId || null) === state.folderId) &&
    (!state.search ||
      entry.name
        .toLocaleLowerCase()
        .includes(state.search.toLocaleLowerCase()));
  const entries = [
    ...folders.map((f) => ({ ...f, kind: "folder" })),
    ...(snapshot.rootFiles || []).map((f) => ({
      ...f,
      id: f.fileId || f.id,
      name: f.name || f.originalName,
      kind: "file",
    })),
    ...folders.flatMap((f) =>
      (f.files || []).map((file) => ({
        ...file,
        id: file.fileId || file.id,
        name: file.name || file.originalName,
        parentFolderId: f.id,
        kind: "file",
      })),
    ),
  ].filter(matches);
  const [key, direction] = state.sort.split("-");
  entries.sort(
    (a, b) =>
      (key === "name"
        ? a.name.localeCompare(b.name, "zh-CN", { numeric: true })
        : key === "size"
          ? (a.size || 0) - (b.size || 0)
          : String(a.updatedAt || a.uploadedAt || "").localeCompare(
              b.updatedAt || b.uploadedAt || "",
            )) * (direction === "desc" ? -1 : 1),
  );
  entries.sort(
    (a, b) => Number(a.kind !== "folder") - Number(b.kind !== "folder"),
  );
  return {
    ...snapshot,
    entries: entries.map((e) => ({ ...e, path: path(e.parentFolderId) })),
    folders,
  };
}
export async function collectDirectoryHandle(handle, prefix = handle.name) {
  const files = [],
    paths = [prefix];
  for await (const child of handle.values()) {
    if (child.kind === "directory") {
      const nested = await collectDirectoryHandle(
        child,
        `${prefix}/${child.name}`,
      );
      files.push(...nested.files);
      paths.push(...nested.paths);
    } else
      files.push({
        file: await child.getFile(),
        path: `${prefix}/${child.name}`,
      });
  }
  return { files, paths };
}
export function collectInputFiles(files) {
  const paths = new Set(),
    result = [];
  for (const file of files) {
    const path = file.webkitRelativePath || file.name,
      parts = path.split("/");
    for (let i = 1; i < parts.length; i++)
      paths.add(parts.slice(0, i).join("/"));
    result.push({ file, path });
  }
  return { files: result, paths: [...paths] };
}
async function collectEntry(entry, prefix = entry.name) {
  if (entry.isFile)
    return {
      files: [
        {
          file: await new Promise((yes, no) => entry.file(yes, no)),
          path: prefix,
        },
      ],
      paths: [],
    };
  const result = { files: [], paths: [prefix] },
    reader = entry.createReader();
  while (true) {
    const children = await new Promise((yes, no) =>
      reader.readEntries(yes, no),
    );
    if (!children.length) break;
    for (const child of children) {
      const nested = await collectEntry(child, `${prefix}/${child.name}`);
      result.files.push(...nested.files);
      result.paths.push(...nested.paths);
    }
  }
  return result;
}
export async function collectDroppedItems(dataTransfer) {
  // Capture handles synchronously while DataTransfer is accessible.
  const entries = [...(dataTransfer.items || [])]
    .filter((i) => i.kind === "file")
    .map((i) => i.webkitGetAsEntry?.())
    .filter(Boolean);
  const fallback = [...dataTransfer.files];
  if (!entries.length) return collectInputFiles(fallback);
  const result = { files: [], paths: [] };
  for (const entry of entries) {
    const nested = await collectEntry(entry);
    result.files.push(...nested.files);
    result.paths.push(...nested.paths);
  }
  return result;
}
