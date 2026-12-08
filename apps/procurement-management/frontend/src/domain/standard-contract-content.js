// Layout and fixed wording: program_resource/下单合同模板.pdf. No sample parties or seal.
export const CONTRACT_TEMPLATE = Object.freeze({
  source: '下单合同模板.pdf',
  sha256: '52ad016edf5bb4137adac5d3284336f16bbf8bada4583c22ceac3c9dddade568',
  title: '订 货 合 同',
  introduction: '供需双方本着互惠互利的原则，现签定如下订货合同：',
});
export const PURCHASE_FIXED_CLAUSES = [
  '七. 违约责任：按中华人民共和国《合同法》规定执行。',
  '八. 解决合同纠纷的方式：双方通过友好协商解决，如不能解决，任何一方均可向经济合同仲裁委员会申请仲裁，或直接向需方当地人民法院起诉。',
  '九. 其他约定事项：未尽适宜，须经双方共同协商作出补充规定，补充规定与本合同具有同等效力。',
  '十. 本合同壹式贰份，供需双方各执壹份，自双方签字盖章后回传日生效，传真、复印件具有同等效力。',
];
export function standardContractClauses(data) {
  return [
    '二. 质量要求：' + (data.quality || ''),
    '三. 结算方式及期限：' + (data.settlement || ''),
    '四. 运输方式及费用的承担：' + (data.transport || ''),
    '五. 包装方式：' + (data.packaging || '需方有要求按照需方要求。需方没有特殊要求，则以整洁、统一、标识清楚、不损坏'),
    '六. 验收标准：' + (data.acceptance || '按需方技术文件和要求验收。验收地：需方仓库。'),
    ...PURCHASE_FIXED_CLAUSES,
  ];
}
