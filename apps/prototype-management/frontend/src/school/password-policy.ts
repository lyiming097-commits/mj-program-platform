export const PASSWORD_PLACEHOLDER = '8–64 位，建议组合字母、数字和符号';
export const PASSWORD_HINT = '密码须为 8–64 位，不可使用纯数字、常见弱密码或与账号过于相似的内容；建议组合字母、数字和符号。';

export function fieldMessages(value: unknown): string[] {
  return (Array.isArray(value) ? value : value ? [value] : []).map(String).filter(Boolean);
}

export function passwordLengthError(value: string): string {
  if (!value) return '请输入密码。';
  if (value.length < 8) return '密码至少需要 8 个字符。';
  if (value.length > 64) return '密码最多允许 64 个字符。';
  return '';
}

export function formFailureMessage(error: unknown): string {
  if (error instanceof TypeError && /fetch|NetworkError|Load failed/i.test(error.message)) {
    return '无法连接后端服务，请检查网络后重试。';
  }
  return error instanceof Error ? error.message : '操作失败，请稍后重试。';
}
