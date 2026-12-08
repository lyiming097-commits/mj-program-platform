import { apiGet } from "@/api";

const REQUIRED_JS_APIS = ["device.geolocation.get"];
let configPromise = null;

function errorMessage(value) {
  if (!value) return "钉钉定位调用失败";
  if (typeof value === "string") return value;
  if (typeof value.errorMessage === "string" && value.errorMessage.trim()) return value.errorMessage;
  if (typeof value.message === "string" && value.message.trim()) return value.message;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function finiteNumber(value) {
  if (value === undefined || value === null || value === "") return null;
  const result = Number(value);
  return Number.isFinite(result) ? result : null;
}

function isDesktopDingTalk() {
  const userAgent = navigator.userAgent || "";
  return /dingtalk/i.test(userAgent)
    && !/(android|iphone|ipad|ipod|mobile|harmonyos)/i.test(userAgent)
    && /(windows|macintosh|mac os x)/i.test(userAgent);
}

function runtime() {
  if (isDesktopDingTalk() && window.DingTalkPC) return { sdk: window.DingTalkPC, platform: "pc" };
  if (window.dd) return { sdk: window.dd, platform: "h5" };
  if (window.DingTalkPC) return { sdk: window.DingTalkPC, platform: "pc" };
  return null;
}

export function isDingTalkContainer() {
  if (/dingtalk/i.test(navigator.userAgent || "")) return true;
  const current = runtime();
  return Boolean(current?.sdk?.env?.platform && current.sdk.env.platform !== "notInDingTalk");
}

function waitForSdk(timeoutMs = 4000) {
  const startedAt = Date.now();
  return new Promise((resolve) => {
    const poll = () => {
      const current = runtime();
      if (current || Date.now() - startedAt >= timeoutMs) {
        resolve(current);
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
    const finish = (error) => {
      if (settled) return;
      settled = true;
      if (error) reject(new Error(errorMessage(error)));
      else resolve();
    };
    if (typeof sdk.error === "function") sdk.error((reason) => finish(reason));
    if (typeof sdk.ready === "function") {
      sdk.ready(() => finish());
      window.setTimeout(() => finish(), 3000);
      return;
    }
    finish();
  });
}

async function configuredRuntime() {
  if (configPromise) return configPromise;
  configPromise = (async () => {
    const current = await waitForSdk();
    if (!current?.sdk) throw new Error("钉钉定位组件未加载完成");
    if (current.platform !== "pc" && typeof current.sdk.config === "function") {
      const config = await apiGet("/api/dingtalk/jsapi_config", {
        url: window.location.href.split("#")[0],
        jsApiList: REQUIRED_JS_APIS.join(","),
      });
      current.sdk.config({
        agentId: config.agentId || undefined,
        corpId: config.corpId || undefined,
        timeStamp: config.timeStamp,
        nonceStr: config.nonceStr,
        signature: config.signature,
        jsApiList: config.jsApiList || REQUIRED_JS_APIS,
      });
      await runWhenReady(current.sdk);
    }
    return current;
  })().catch((error) => {
    configPromise = null;
    throw error;
  });
  return configPromise;
}

function normalizeLocation(result = {}) {
  const source = result.location && typeof result.location === "object" ? result.location : result;
  const latitude = finiteNumber(source.latitude ?? source.lat);
  const longitude = finiteNumber(source.longitude ?? source.lng);
  if (latitude === null || longitude === null) throw new Error("钉钉没有返回有效坐标");
  return {
    latitude,
    longitude,
    accuracy: finiteNumber(source.accuracy ?? source.radius),
  };
}

export async function getDingTalkLocation() {
  if (!isDingTalkContainer()) throw new Error("当前不在钉钉环境中");
  const { sdk } = await configuredRuntime();
  const getLocation = sdk?.device?.geolocation?.get;
  if (typeof getLocation !== "function") throw new Error("当前钉钉版本不支持定位接口");
  return new Promise((resolve, reject) => {
    try {
      getLocation({
        targetAccuracy: 100,
        coordinate: 1,
        withReGeocode: true,
        useCache: false,
        onSuccess: (result) => {
          try {
            resolve(normalizeLocation(result || {}));
          } catch (error) {
            reject(error);
          }
        },
        onFail: (reason) => reject(new Error(errorMessage(reason))),
      });
    } catch (error) {
      reject(new Error(errorMessage(error)));
    }
  });
}
