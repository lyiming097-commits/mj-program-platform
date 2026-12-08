export const PAGE_UPDATE_REQUIRED_EVENT = "prototype-management:page-update-required";

export function withPageUpdateNotice(method) {
  return async (...args) => {
    try {
      return await method(...args);
    } catch (error) {
      if (error?.code === "REMOVED_PRODUCT_FIELD") {
        window.dispatchEvent(new CustomEvent(PAGE_UPDATE_REQUIRED_EVENT));
      }
      throw error;
    }
  };
}
