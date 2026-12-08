// Source type is supplied by the API, independently of redacted preview anchors.
export const proposalTypeOptions = [
  { value: 'all', label: '全部类型' },
  { value: 'annotation', label: '标注提议' },
  { value: 'normal', label: '普通提议' },
];
export function proposalTypeLabel(value) {
  return value === 'annotation' ? '标注提议' : value === 'normal' ? '普通提议' : '类型待同步';
}
