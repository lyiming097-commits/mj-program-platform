import { onBeforeUnmount, ref, watch } from 'vue';
import { DEVICE_SETTINGS_RESET, clearDeviceSettings, defaultDeviceSettings, normalizeDeviceSettings, readDeviceSettings, writeDeviceSettings } from '../ui/preview-device.js';

export function usePreviewDevice(identity) {
  const settings=ref(readDeviceSettings(identity()));
  function reset(){settings.value=defaultDeviceSettings();}
  function update(value){settings.value=normalizeDeviceSettings(value);writeDeviceSettings(identity(),settings.value);}
  watch(identity,(next,previous)=>{if(next!==previous){clearDeviceSettings();settings.value=readDeviceSettings(next);}},{flush:'sync'});
  window.addEventListener(DEVICE_SETTINGS_RESET,reset);
  onBeforeUnmount(()=>window.removeEventListener(DEVICE_SETTINGS_RESET,reset));
  return {settings,update};
}
