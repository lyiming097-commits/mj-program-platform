import { productDisplayPrice } from './priceDisplay'

export function isLecternDisplayProduct(product) {
  return product?.category_name === '讲台显示器系列产品'
    || product?.category_path?.includes('讲台显示器系列产品') === true
}

export function screenTouchLabel(product) {
  const fields = product?.commodity?.fields || product?.commodity_info?.fields || []
  const specification = fields.find(field => field.enabled !== false && field.name === '触控规格')
  const value = String(specification?.value || '').trim()
  if (value) return value.endsWith('屏') ? value : `${value}屏`
  // Use the archive's actual name when the commodity has no touch field.
  const name = String(product?.name || '').trim()
  return name.match(/电磁电容屏|电容屏|电磁屏/)?.[0] || name || '触控规格未填写'
}

export function screenVariants(product) {
  if (!isLecternDisplayProduct(product)) return []
  const members = product.commodity_products?.length ? product.commodity_products : [product]
  return members.filter(member => member?.id).map(member => {
    const price = productDisplayPrice(member)
    return {
      product: member,
      label: screenTouchLabel(member),
      model: String(member.model || '').trim() || '型号未填写',
      price,
      priceLabel: member.display_price_label || product.display_price_label || '媒体价格',
    }
  })
}
