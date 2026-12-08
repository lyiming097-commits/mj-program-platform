const desktopSections = [
  {
    id: "basic", title: "基本信息", description: "维护项目的基础属性",
    fields: ["number", "creator", "createdAt", "name", "type", "customer", "priority", "cycle", "summary"],
  },
  {
    id: "execution", title: "执行状态", description: "查看项目当前状态并维护执行安排",
    fields: ["owner", "stage", "stageOwner", "risk", "start", "due"], participants: true,
  },
  { id: "schedule" },
  {
    id: "product", title: "关联产品", description: "维护项目的产品关联",
    fields: ["productPicker"],
  },
  { id: "hardware" },
  { id: "software" },
];

export function projectAttributeSections() {
  return desktopSections;
}

const creationTimeFormatter = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Shanghai",
  year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

export function formatProjectCreationTime(value) {
  if (typeof value !== "string" || !value.trim()) return "未记录";
  const source = value.trim().replace(" ", "T");
  const match = source.match(/^(\d{4})-(\d{2})-(\d{2})T\d{2}:\d{2}/);
  if (!match) return "未记录";
  const [, year, month, day] = match.map(Number);
  const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
  if (month < 1 || month > 12 || day < 1 || day > lastDay) return "未记录";
  const zonedSource = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(source) ? source : `${source}+08:00`;
  const date = new Date(zonedSource);
  if (!Number.isFinite(date.getTime())) return "未记录";
  const parts = Object.fromEntries(creationTimeFormatter.formatToParts(date).map((part) => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
}
