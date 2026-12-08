export function projectStageDueRange(start, due) {
  if (!start || !due) {
    return { min: "", max: "", hint: "请先填写项目开始日期和正式上市日期，再设置节点需要完成时间。" };
  }
  if (due <= start) {
    return { min: "", max: "", hint: "项目开始日期须早于正式上市日期，请先调整项目日期，再设置节点需要完成时间。" };
  }

  const nextDay = new Date(`${start}T00:00:00Z`);
  nextDay.setUTCDate(nextDay.getUTCDate() + 1);
  return { min: nextDay.toISOString().slice(0, 10), max: due, hint: "" };
}

export function projectStageDueError(start, due, value) {
  if (!value) return "";
  const range = projectStageDueRange(start, due);
  if (range.hint) return range.hint;
  if (value < range.min || value > range.max) {
    return `节点需要完成时间 ${value} 必须晚于项目开始日期 ${start}，且不晚于正式上市日期 ${due}。请先调整项目开始日期或正式上市日期。`;
  }
  return "";
}
