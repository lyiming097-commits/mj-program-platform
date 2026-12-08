export function navigateBack(fallbackPath = "/") {
  if (window.history.length > 1) {
    window.history.back();
    return;
  }
  window.location.assign(fallbackPath);
}
