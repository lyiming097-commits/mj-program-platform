import { useWarehouseToast } from './useWarehouseToast.js';

export function notifyDisabled(toast, reason) {
  const text = String(reason || '').trim();
  return text ? toast.warning(text, { duration: 4200 }) : '';
}

export function useDisabledToast() {
  const toast = useWarehouseToast();
  return reason => notifyDisabled(toast, reason);
}
