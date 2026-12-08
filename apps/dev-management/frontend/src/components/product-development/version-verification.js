export const VERSION_VERIFICATION_LABELS = {
  procurement: "采购核验",
  production: "生产核验",
  test: "测试核验",
};

export function verificationTime(value) {
  const date = new Date(value);
  if (!value || !Number.isFinite(date.getTime())) return "核验时间未记录";
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
  }).format(date).replaceAll("/", "-");
}
