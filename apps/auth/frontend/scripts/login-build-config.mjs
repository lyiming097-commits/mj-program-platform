const REQUIRED_LOGIN_CONFIG = ['VITE_DING_CLIENT_ID', 'VITE_DING_CORP_ID'];

export function validateLoginBuildConfig(env, mode = 'production') {
  const missing = REQUIRED_LOGIN_CONFIG.filter((key) => {
    const value = String(env[key] || '').trim();
    return !value || /^\$[^$]+\$$/.test(value) || /^\$\{[^}]+\}$/.test(value);
  });
  if (missing.length) {
    throw new Error(`Auth 构建缺少钉钉登录配置：${missing.join(', ')}。请通过构建环境传入配置，禁止发布空配置登录页。`);
  }
  if (mode === 'production' && ['1', 'true', 'yes', 'y', 'on'].includes(String(env.VITE_AUTH_DEV_LOGIN || '').trim().toLowerCase())) {
    throw new Error('Auth 生产构建禁止启用 VITE_AUTH_DEV_LOGIN。');
  }
}

export function loginBuildConfigGuard() {
  return {
    name: 'auth-login-build-config',
    apply: 'build',
    configResolved(config) {
      validateLoginBuildConfig(config.env, config.mode);
    },
  };
}
