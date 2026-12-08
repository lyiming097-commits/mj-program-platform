export function frontendPreviewHmr(appId, fallback = undefined) {
  if (process.env.MJ_FRONTEND_PREVIEW !== "1") return fallback;
  const clientPort = Number(process.env.FRONTEND_PREVIEW_CLIENT_PORT || 4433);
  const protocol = process.env.FRONTEND_PREVIEW_CLIENT_PROTOCOL === "ws" ? "ws" : "wss";
  return {
    clientPort,
    path: `/__preview/ws/${appId}`,
    protocol,
  };
}
