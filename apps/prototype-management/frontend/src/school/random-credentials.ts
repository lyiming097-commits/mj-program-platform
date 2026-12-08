export const CREDENTIALS_GENERATION_ERROR = '无法安全生成账号和密码，请手动填写后重试。';
export const CREDENTIALS_GENERATED_NOTICE = '已生成账号和密码，可继续修改后创建。';
export const REPLACE_CREDENTIALS_TITLE = '重新生成账号和密码？';
export const REPLACE_CREDENTIALS_MESSAGE = '将替换已填写的账号和密码，其他信息保持不变。';

const USERNAME_CHARACTERS = 'abcdefghijklmnopqrstuvwxyz0123456789';
const PASSWORD_GROUPS = [
  'abcdefghijklmnopqrstuvwxyz',
  'ABCDEFGHIJKLMNOPQRSTUVWXYZ',
  '0123456789',
  '!@#$%_-+',
];

// Reject the incomplete tail so every index has the same probability.
function randomIndex(length: number): number {
  const value = new Uint32Array(1);
  const limit = Math.floor(0x100000000 / length) * length;
  do { globalThis.crypto.getRandomValues(value); } while (value[0]! >= limit);
  return value[0]! % length;
}

function randomCharacter(characters: string): string {
  return characters[randomIndex(characters.length)]!;
}

export function generateAccountCredentials(): { username: string; password: string } {
  if (typeof globalThis.crypto?.getRandomValues !== 'function') {
    throw new Error(CREDENTIALS_GENERATION_ERROR);
  }
  const username = 'user_' + Array.from({ length: 12 }, () => randomCharacter(USERNAME_CHARACTERS)).join('');
  const password = PASSWORD_GROUPS.map(randomCharacter);
  const characters = PASSWORD_GROUPS.join('');
  while (password.length < 16) password.push(randomCharacter(characters));
  for (let index = password.length - 1; index > 0; index--) {
    const other = randomIndex(index + 1);
    [password[index], password[other]] = [password[other]!, password[index]!];
  }
  return { username, password: password.join('') };
}
