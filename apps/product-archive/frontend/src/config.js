export const APP_PATH = "/";
export const PRODUCT_ARCHIVE_PATH = "/product-archive";

const configuredApiBase = String(import.meta.env.VITE_API_BASE_URL || "").trim();
export const API_BASE_URL = configuredApiBase || window.location.origin;
