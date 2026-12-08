export const notificationLevels = [
  { value: "accept", label: "确认并接受通知", action: "确认并接受", completed: "已接受", pending: "未接受", statement: "本人已阅读并知晓本次通知的全部内容，并同意按通知要求执行相关规定" },
  { value: "ordinary", label: "普通通知", action: "已读", completed: "已读", pending: "未读", statement: "" },
  { value: "cc", label: "抄送通知", action: "关闭", completed: "已读", pending: "未读", statement: "" },
];

export function notificationLevel(value) {
  if (value === "confirm") return { value: "confirm", label: "确认（历史）", action: "确认知晓", completed: "已确认", pending: "未确认", statement: "本人已阅读并知晓本次通知的全部内容" };
  return notificationLevels.find(item => item.value === value) || notificationLevels[1];
}
