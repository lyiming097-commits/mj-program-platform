let loader;

export function loadAMap(config) {
  if (window.AMap) return Promise.resolve(window.AMap);
  if (loader) return loader;
  window._AMapSecurityConfig = { securityJsCode: config.securityCode };
  loader = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = `https://webapi.amap.com/maps?v=2.0&key=${encodeURIComponent(config.key)}&plugin=AMap.PlaceSearch,AMap.Geocoder,AMap.Geolocation,AMap.Scale`;
    script.async = true;
    script.onload = () => window.AMap ? resolve(window.AMap) : reject(new Error("高德地图加载失败"));
    script.onerror = () => reject(new Error("高德地图加载失败，请检查网络"));
    document.head.appendChild(script);
  });
  return loader;
}
