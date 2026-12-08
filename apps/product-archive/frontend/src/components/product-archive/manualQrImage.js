import QRCode from "qrcode";

const QR_IMAGE_OPTIONS = {
  width: 512,
  margin: 4,
  errorCorrectionLevel: "M",
  color: { dark: "#000000ff", light: "#ffffffff" },
};

export function manualQrUrl(value) {
  const url = String(value || "").trim();
  return url === "不准备提供" ? "" : url;
}

export function createManualQrPng(url) {
  // Defer encoding so the click handler can start clipboard.write immediately.
  return Promise.resolve().then(async () => {
    const canvas = document.createElement("canvas");
    await QRCode.toCanvas(canvas, url, QR_IMAGE_OPTIONS);
    return new Promise((resolve, reject) => canvas.toBlob(blob => {
      if (blob) resolve(blob);
      else reject(new Error("二维码图片生成失败"));
    }, "image/png"));
  });
}
