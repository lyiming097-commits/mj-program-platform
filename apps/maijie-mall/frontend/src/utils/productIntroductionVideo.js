// The product archive detail owns this field; local mall media is not a fallback.
export function productIntroductionVideoUrl(archiveProduct) {
  const value = archiveProduct?.introductionVideoUrl
  if (typeof value !== 'string') return ''
  const url = value.trim()
  return /^(https?:\/\/|\/(?!\/))/i.test(url) ? url : ''
}
