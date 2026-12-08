// CSS layout pixels, without simulated browser chrome, UA or hardware features.
export const mobileDevices = [
  { value: 'iphone-13', name: 'iPhone 13', width: 390, height: 844 },
  { value: 'iphone-14-pro', name: 'iPhone 14 Pro', width: 393, height: 852 },
  { value: 'iphone-16-pro', name: 'iPhone 16 Pro', width: 402, height: 874 },
  { value: 'iphone-16-pro-max', name: 'iPhone 16 Pro Max', width: 440, height: 956 },
  { value: 'pixel-7', name: 'Google Pixel 7', width: 412, height: 915 },
  { value: 'galaxy-s24', name: 'Samsung Galaxy S24', width: 360, height: 780 },
  { value: 'ipad-mini', name: 'iPad mini', width: 768, height: 1024 },
  { value: 'ipad-pro-11', name: 'iPad Pro 11', width: 834, height: 1194 },
];
export const desktopViewports = [
  { value: 'fill', label: '填满预览区' },
  ...[[1024,768],[1366,768],[1440,900],[1920,1080]].map(([width,height]) => ({ value: `${width}x${height}`, label: `${width} × ${height}`, width, height })),
  { value: 'custom', label: '自定义尺寸' },
];
export const mobileDeviceOptions = [...mobileDevices.map(d => ({ value: d.value, label: d.name, description: `${d.width} × ${d.height} CSS 像素` })), { value: 'custom', label: '自定义尺寸' }];
export const deviceFrameColors = [{value:'black',label:'黑色'},{value:'white',label:'白色'},{value:'silver',label:'银色'}];
export const DEVICE_SETTINGS_RESET = 'prototype-preview-device-reset';
const storageKey = 'mj-prototype-management:preview-device:v1';
let memory = null;
export const defaultDeviceSettings = () => ({ mode:'desktop', desktop:'fill', mobile:'iphone-16-pro', desktopWidth:1440, desktopHeight:900, mobileWidth:402, mobileHeight:874, orientation:'portrait', frameColor:'black', background:'#F5F5F5', scaleMode:'fit' });
export const validDeviceDimension = value => /^\d+$/.test(String(value)) && Number.isInteger(Number(value)) && Number(value)>=240 && Number(value)<=3840;
export const validDeviceBackground = value => /^#[a-f\d]{6}$/i.test(value);
export function normalizeDeviceSettings(value) {
  const result = defaultDeviceSettings();
  if (!value || typeof value !== 'object') return result;
  for (const field of ['desktopWidth','desktopHeight','mobileWidth','mobileHeight']) if(validDeviceDimension(value[field])) result[field]=Number(value[field]);
  if (value.mode==='mobile') result.mode='mobile';
  if (desktopViewports.some(d=>d.value===value.desktop)) result.desktop=value.desktop;
  if (value.mobile==='custom'||mobileDevices.some(d=>d.value===value.mobile)) result.mobile=value.mobile;
  if (value.orientation==='landscape') result.orientation='landscape';
  if (deviceFrameColors.some(c=>c.value===value.frameColor)) result.frameColor=value.frameColor;
  if (validDeviceBackground(value.background)) result.background=value.background.toUpperCase();
  if (value.scaleMode==='actual') result.scaleMode='actual';
  return result;
}
export function deviceViewport(settings) {
  const s=normalizeDeviceSettings(settings);
  if(s.mode==='desktop') {
    if(s.desktop==='fill') return null;
    const preset=desktopViewports.find(d=>d.value===s.desktop);
    return {width:preset?.width||s.desktopWidth,height:preset?.height||s.desktopHeight};
  }
  const preset=mobileDevices.find(d=>d.value===s.mobile);
  const width=preset?.width||s.mobileWidth,height=preset?.height||s.mobileHeight;
  return s.orientation==='landscape'?{width:height,height:width}:{width,height};
}
// Historical evidence can contain a smaller embedded viewport than custom UI limits.
export function validSavedViewport(value) {
  return !!value && ['width','height'].every(k=>Number.isInteger(value[k])&&value[k]>0&&value[k]<=8192) && value.width*value.height<=16*1024*1024;
}
export function readDeviceSettings(identity) {
  if(!identity) return defaultDeviceSettings();
  try { const stored=sessionStorage.getItem(storageKey); if(stored)memory=JSON.parse(stored); } catch { /* This preview keeps an in-memory copy if storage is unavailable. */ }
  if(memory?.identity!==identity) {
    memory=null;
    try { sessionStorage.removeItem(storageKey); } catch { /* No storage required. */ }
  }
  return normalizeDeviceSettings(memory?.settings);
}
export function writeDeviceSettings(identity,settings) {
  if(!identity)return;
  memory={identity,settings:normalizeDeviceSettings(settings)};
  try { sessionStorage.setItem(storageKey,JSON.stringify(memory)); } catch { /* In-memory fallback lasts for this preview. */ }
}
export function clearDeviceSettings() {
  memory=null;
  try { sessionStorage.removeItem(storageKey); } catch { /* No storage required. */ }
  if(typeof window!=='undefined')window.dispatchEvent(new Event(DEVICE_SETTINGS_RESET));
}
