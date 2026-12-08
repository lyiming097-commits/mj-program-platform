const HTTP_LINK_PATTERN = /https?:\/\/[^\s<>"'，。；：！？、）】》」』]+/giu;
const TRAILING_LINK_PUNCTUATION = /[.,;:!?)\]}，。；：！？、）】》」』]+$/u;

export function extractProjectOutputLinks(value) {
  const candidates = String(value || "").match(HTTP_LINK_PATTERN) || [];
  const seen = new Set();
  const links = [];
  candidates.forEach((candidate) => {
    const trimmed = candidate.replace(TRAILING_LINK_PUNCTUATION, "");
    if (!trimmed) return;
    try {
      const url = new URL(trimmed);
      if (!validProjectOutputLink(url.href)) return;
      if (seen.has(url.href)) return;
      seen.add(url.href);
      links.push(url.href);
    } catch {
      // Ignore incomplete or malformed URL-like text.
    }
  });
  return links;
}

export function projectOutputLinkLabel(link) {
  const name = String(link?.name || "").trim();
  if (name) return name;
  try {
    return new URL(String(link?.url || "")).hostname || String(link?.url || "");
  } catch {
    return String(link?.url || "");
  }
}

export function validProjectOutputLink(value) {
  try {
    const url = new URL(String(value || "").trim());
    return (url.protocol === "http:" || url.protocol === "https:")
      && Boolean(url.hostname) && !url.username && !url.password;
  } catch {
    return false;
  }
}

export function projectOutputLinkNavigation(value, {
  origin,
  userAgent = "",
  platform = "",
  portalEmbedded = false,
  portalDingTalk = false,
} = {}) {
  if (!validProjectOutputLink(value)) return null;
  const url = new URL(String(value).trim());
  const client = String(platform || "").toLowerCase();
  const mobile = ["ios", "android"].includes(client)
    || /android|iphone|ipad|ipod|mobile|harmonyos/i.test(userAgent);
  const desktopDingTalk = !mobile && (
    portalDingTalk || client === "pc"
    || (!client && /dingtalk/i.test(userAgent)
      && /windows|macintosh|mac os x|dingtalk-win|webdt\/pc/i.test(userAgent))
  );

  if (desktopDingTalk) {
    const destination = origin && url.protocol === "https:" && url.hostname === "alidocs.dingtalk.com"
      ? new URL(`/dev-management/open-alidoc.html#${encodeURIComponent(url.href)}`, origin).href
      : url.href;
    const appLink = new URL("https://applink.dingtalk.com/page/link");
    appLink.searchParams.set("url", destination);
    appLink.searchParams.set("targetDesktop", "workbench");
    return { href: appLink.href, ...(portalEmbedded ? { target: "_top" } : {}), mode: "dingtalk" };
  }
  return { href: url.href, target: "_blank", rel: "noopener noreferrer", mode: "new-page" };
}
