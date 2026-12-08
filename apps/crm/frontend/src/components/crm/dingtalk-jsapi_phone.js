import { apiGet } from '@/api';

const REQUIRED_JS_APIS = [
  'device.geolocation.get',
  'biz.util.uploadImageFromCamera',
];

let configPromise = null;

function formatDingTalkError(value) {
  if (!value) return '钉钉接口调用失败';
  if (typeof value === 'string') return value;
  if (typeof value?.errorMessage === 'string' && value.errorMessage.trim()) return value.errorMessage;
  if (typeof value?.message === 'string' && value.message.trim()) return value.message;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function toFiniteNumber(value) {
  if (value === undefined || value === null || value === '') return null;
  const numberValue = Number(value);
  return Number.isFinite(numberValue) ? numberValue : null;
}

function isDesktopDingTalk() {
  const userAgent = navigator.userAgent || '';
  return /dingtalk/i.test(userAgent)
    && !/(android|iphone|ipad|ipod|mobile|harmonyos)/i.test(userAgent)
    && /(windows|macintosh|mac os x)/i.test(userAgent);
}

function getDingTalkRuntime() {
  if (isDesktopDingTalk() && window.DingTalkPC) {
    return { sdk: window.DingTalkPC, platform: 'pc' };
  }
  if (window.dd) {
    return { sdk: window.dd, platform: 'h5' };
  }
  if (window.DingTalkPC) {
    return { sdk: window.DingTalkPC, platform: 'pc' };
  }
  return null;
}

export function isDingTalkContainer() {
  const userAgent = navigator.userAgent || '';
  if (/dingtalk/i.test(userAgent)) return true;
  const runtime = getDingTalkRuntime();
  return Boolean(runtime?.sdk?.env?.platform && runtime.sdk.env.platform !== 'notInDingTalk');
}

function waitForDingTalkSdk(timeoutMs = 10000) {
  const startedAt = Date.now();
  return new Promise((resolve) => {
    const poll = () => {
      const runtime = getDingTalkRuntime();
      if (runtime) {
        resolve(runtime);
        return;
      }
      if (Date.now() - startedAt >= timeoutMs) {
        resolve(null);
        return;
      }
      window.setTimeout(poll, 80);
    };
    poll();
  });
}

function runWhenReady(sdk) {
  return new Promise((resolve, reject) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      resolve();
    };
    if (typeof sdk.error === 'function') {
      sdk.error((reason) => {
        if (settled) return;
        settled = true;
        reject(new Error(formatDingTalkError(reason)));
      });
    }
    if (typeof sdk.ready === 'function') {
      sdk.ready(finish);
      window.setTimeout(finish, 3000);
      return;
    }
    finish();
  });
}

async function ensureDingTalkConfigured() {
  if (configPromise) return configPromise;
  configPromise = (async () => {
    const runtime = await waitForDingTalkSdk();
    if (!runtime?.sdk) {
      throw new Error('钉钉 JS-SDK 未加载完成');
    }

    const sdk = runtime.sdk;
    if (runtime.platform !== 'pc' && typeof sdk.config === 'function') {
      const config = await apiGet('/api/dingtalk/jsapi_config', {
        url: window.location.href.split('#')[0],
        jsApiList: REQUIRED_JS_APIS.join(','),
      });
      sdk.config({
        agentId: config.agentId || undefined,
        corpId: config.corpId || undefined,
        timeStamp: config.timeStamp,
        nonceStr: config.nonceStr,
        signature: config.signature,
        jsApiList: config.jsApiList || REQUIRED_JS_APIS,
      });
      await runWhenReady(sdk);
    }

    return runtime;
  })().catch((error) => {
    configPromise = null;
    throw error;
  });
  return configPromise;
}

function normalizeLocationResult(result = {}) {
  const source = result?.location && typeof result.location === 'object'
    ? { ...result.location, rawEnvelope: result }
    : result;
  const latitude = source.latitude ?? source.lat;
  const longitude = source.longitude ?? source.lng;
  const address = source.address || source.formattedAddress || source.snippet || source.name || [
    source.province,
    source.city,
    source.district,
    source.road,
  ].filter(Boolean).join('');
  return {
    address: String(address || '').trim(),
    location: {
      lat: toFiniteNumber(latitude),
      lng: toFiniteNumber(longitude),
      latitude: toFiniteNumber(latitude),
      longitude: toFiniteNumber(longitude),
      accuracy: source.accuracy ?? source.radius ?? '',
      province: source.province || '',
      city: source.city || '',
      district: source.district || '',
      road: source.road || '',
      provider: 'dingtalk',
      raw: source,
    },
  };
}

export async function getDingTalkLocation() {
  if (!isDingTalkContainer()) {
    throw new Error('请在钉钉内获取定位');
  }
  const { sdk } = await ensureDingTalkConfigured();
  const getLocation = sdk?.device?.geolocation?.get;
  if (typeof getLocation !== 'function') {
    throw new Error('当前钉钉版本不支持定位接口');
  }
  return new Promise((resolve, reject) => {
    try {
      getLocation({
        targetAccuracy: 100,
        coordinate: 1,
        withReGeocode: true,
        useCache: false,
        onSuccess: (result) => resolve(normalizeLocationResult(result || {})),
        onFail: (reason) => reject(new Error(formatDingTalkError(reason))),
      });
    } catch (error) {
      reject(new Error(formatDingTalkError(error)));
    }
  });
}

function firstPhotoValue(result = {}) {
  if (Array.isArray(result)) return result[0] || '';
  const mediaIds = Array.isArray(result.mediaIds)
    ? result.mediaIds
    : Array.isArray(result.media_ids)
      ? result.media_ids
      : Array.isArray(result.files)
        ? result.files
        : [];
  const urls = Array.isArray(result.urls)
    ? result.urls
    : Array.isArray(result.localIds)
      ? result.localIds
      : Array.isArray(result.local_ids)
        ? result.local_ids
        : [];
  return mediaIds[0] || urls[0] || result.mediaId || result.media_id || result.url || result.localId || result.local_id || '';
}

function normalizePhotoResult(result = {}) {
  const first = firstPhotoValue(result);
  const firstObject = first && typeof first === 'object' ? first : {};
  const firstString = typeof first === 'string' ? first : '';
  const mediaId = firstObject.mediaId || firstObject.media_id || '';
  const url = firstString || firstObject.url || '';
  const localId = firstObject.localId || firstObject.local_id || '';
  return {
    id: String(mediaId || url || localId || `ding-photo-${Date.now()}`).trim(),
    mediaId: String(mediaId).trim(),
    url: String(url).trim(),
    localId: String(localId).trim(),
    source: 'dingtalk-watermark-camera',
    capturedAt: new Date().toISOString(),
    raw: result,
  };
}

function formatWatermarkTime() {
  const now = new Date();
  const date = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
  const time = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
  return `${date} ${time}`;
}

export async function captureDingTalkVisitPhoto({ customerName = '', visitorName = '', address = '' } = {}) {
  if (!isDingTalkContainer()) {
    throw new Error('请在钉钉内拍摄签到凭证');
  }
  const { sdk } = await ensureDingTalkConfigured();
  const camera = sdk?.biz?.util?.uploadImageFromCamera;
  if (typeof camera !== 'function') {
    throw new Error('当前钉钉版本不支持水印相机接口');
  }

  return new Promise((resolve, reject) => {
    try {
      const username = [visitorName, customerName].filter(Boolean).join(' / ');
      camera({
        compression: true,
        quality: 85,
        resize: 85,
        stickers: {
          time: formatWatermarkTime(),
          dateWeather: formatWatermarkTime().slice(0, 10),
          username,
          address,
        },
        onSuccess: (result) => resolve(normalizePhotoResult(result || {})),
        onFail: (reason) => reject(new Error(formatDingTalkError(reason))),
      });
    } catch (error) {
      reject(new Error(formatDingTalkError(error)));
    }
  });
}
