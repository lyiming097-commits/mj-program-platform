import { inject } from "vue";

export const PRODUCT_ARCHIVE_WORKSPACE_CONTEXT_KEY = Symbol("PRODUCT_ARCHIVE_WORKSPACE_CONTEXT");

export function useProductArchiveWorkspaceContext() {
  const context = inject(PRODUCT_ARCHIVE_WORKSPACE_CONTEXT_KEY);
  if (!context) throw new Error("Product archive workspace context is not provided");
  return context;
}
