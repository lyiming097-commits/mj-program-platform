const IMAGE_EXTENSIONS = /\.(?:avif|bmp|gif|jpe?g|png|svg|tiff?|webp)$/i;

export function isWorkLogImage(file) {
  const contentType = String(file?.type || file?.contentType || file?.mimeType || '').trim().toLowerCase();
  if (contentType.startsWith('image/')) return true;
  if (contentType && !['application/octet-stream', 'binary/octet-stream'].includes(contentType)) return false;
  return IMAGE_EXTENSIONS.test(String(file?.name || ''));
}

export function formatWorkLogAttachmentName(value, maxLength = 30) {
  const name = String(value ?? '');
  const characters = Array.from(name);
  if (characters.length <= maxLength) return name;

  const extensionIndex = name.lastIndexOf('.');
  const extension = extensionIndex > 0 ? name.slice(extensionIndex) : '';
  const stem = extension ? name.slice(0, extensionIndex) : name;
  const extensionLength = Array.from(extension).length;
  const stemBudget = Math.max(2, maxLength - extensionLength - 3);
  const leftLength = Math.ceil(stemBudget / 2);
  const rightLength = Math.max(1, stemBudget - leftLength);
  const stemCharacters = Array.from(stem);
  return `${stemCharacters.slice(0, leftLength).join('')}...${stemCharacters.slice(-rightLength).join('')}${extension}`;
}
