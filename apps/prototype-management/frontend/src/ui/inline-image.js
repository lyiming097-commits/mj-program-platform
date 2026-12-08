// Decode locally: production CSP intentionally does not allow fetch(data:...).
export function inlineImageBlob(source) {
  const match = /^data:(image\/(?:png|jpeg|gif|webp));base64,([a-z0-9+/]*={0,2})$/i.exec(source);
  if (!match) throw new Error('正文图片无效，请重新粘贴上传。');
  if (match[2].length > Math.ceil(40 * 1048576 / 3) * 4) throw new Error('粘贴图片不能超过 40 MB。');
  let binary;
  try { binary = atob(match[2]); }
  catch { throw new Error('正文图片无效，请重新粘贴上传。'); }
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index++) bytes[index] = binary.charCodeAt(index);
  return new Blob([bytes], { type: match[1].toLowerCase() });
}
