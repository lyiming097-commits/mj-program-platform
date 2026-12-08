const status = document.getElementById("status");
const retry = document.getElementById("retry");

try {
  const url = new URL(decodeURIComponent(location.hash.slice(1)));
  if (url.protocol !== "https:" || url.hostname !== "alidocs.dingtalk.com" || url.username || url.password) {
    throw new Error("Invalid document URL");
  }
  retry.href = url.href;
  setTimeout(() => {
    status.textContent = "未能自动打开钉钉文档，请点击下方链接重试。";
    retry.hidden = false;
  }, 8000);
  location.replace(url.href);
} catch {
  status.textContent = "钉钉文档链接无效，无法打开。";
}
