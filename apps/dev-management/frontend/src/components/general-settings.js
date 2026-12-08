export const RETAINED_VERSION_COUNT_MIN = 1;
export const RETAINED_VERSION_COUNT_MAX = 10000;
export const VERSION_ATTACHMENT_RETENTION_DAYS = 60;

function integer(value, fallback) {
  const parsed = Number(value);
  return Number.isInteger(parsed) ? parsed : fallback;
}

export function normalizeRetentionConfig(data = {}) {
  const source = data?.versionAttachmentRetention || {};
  return {
    enabled: source.enabled === true,
    retainedVersionCount: integer(source.retainedVersionCount, 50),
  };
}

export function validateRetentionConfig(config = {}) {
  if (!Number.isInteger(Number(config.retainedVersionCount))
    || Number(config.retainedVersionCount) < RETAINED_VERSION_COUNT_MIN
    || Number(config.retainedVersionCount) > RETAINED_VERSION_COUNT_MAX) {
    return "保留版本数必须是 1 到 10000 之间的整数";
  }
  return "";
}

export function retentionRiskMessage() {
  return `启用后修改会立即生效，窗口外附件将在固定 ${VERSION_ATTACHMENT_RETENTION_DAYS} 天后永久删除。请确认已了解此风险。`;
}
