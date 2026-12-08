const IMAGE_DATA_URL_PATTERN = /^data:(image\/[a-z0-9.+-]+);base64,([a-z0-9+/=\s]+)$/i;

export function imageDataUrlToBlob(dataUrl, decodeBase64 = globalThis.atob) {
  const value = String(dataUrl || "").trim();
  const match = IMAGE_DATA_URL_PATTERN.exec(value);
  if (!match || typeof decodeBase64 !== "function") {
    throw new TypeError("Invalid image data URL");
  }

  const binary = decodeBase64(match[2].replace(/\s+/g, ""));
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  return new Blob([bytes], { type: match[1].toLowerCase() });
}

export function createImageObjectUrl(dataUrl, urlApi = globalThis.URL) {
  if (!urlApi || typeof urlApi.createObjectURL !== "function") {
    throw new TypeError("Object URLs are not supported");
  }
  return urlApi.createObjectURL(imageDataUrlToBlob(dataUrl));
}

export function revokeImageObjectUrl(url, urlApi = globalThis.URL) {
  const value = String(url || "").trim();
  if (!value.startsWith("blob:") || !urlApi || typeof urlApi.revokeObjectURL !== "function") return;
  urlApi.revokeObjectURL(value);
}
