import { locationClip } from './annotation-location.js';
// All geometry is in source pixels, independently of CSS scaling and devicePixelRatio.
export function clampRegion(region, width, height) {
  const x = Math.max(0, Math.min(width - 1, Math.round(Number(region.x) || 0)));
  const y = Math.max(0, Math.min(height - 1, Math.round(Number(region.y) || 0)));
  return { x, y, width: Math.max(1, Math.min(width - x, Math.round(Number(region.width) || 1))), height: Math.max(1, Math.min(height - y, Math.round(Number(region.height) || 1))) };
}

export function cropCanvas(source, region) {
  const area = clampRegion(region, source.width, source.height);
  const canvas = source.ownerDocument.createElement('canvas');
  canvas.width = area.width; canvas.height = area.height;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('当前浏览器无法处理画面，请手动上传。');
  context.drawImage(source, area.x, area.y, area.width, area.height, 0, 0, area.width, area.height);
  return canvas;
}

export function drawAnnotations(context, annotations) {
  for (const item of annotations) {
    context.save(); context.strokeStyle = context.fillStyle = item.color;
    context.lineWidth = item.width; context.lineCap = context.lineJoin = 'round';
    const [start, end = start] = [item.points[0], item.points.at(-1)];
    if (item.tool === 'text') {
      context.font = `${Math.max(16, item.width * 6)}px sans-serif`; context.textBaseline = 'top';
      item.text.split('\n').forEach((line, index) => context.fillText(line, start.x, start.y + index * Math.max(20, item.width * 7)));
    } else if (item.tool === 'rectangle') {
      context.strokeRect(start.x, start.y, end.x - start.x, end.y - start.y);
    } else {
      context.beginPath(); context.moveTo(start.x, start.y);
      for (const point of item.points.slice(1)) context.lineTo(point.x, point.y);
      if (item.points.length === 1) context.lineTo(start.x + 0.1, start.y);
      context.stroke();
      if (item.tool === 'arrow') {
        const angle = Math.atan2(end.y - start.y, end.x - start.x), length = Math.max(12, item.width * 4);
        context.beginPath(); context.moveTo(end.x - length * Math.cos(angle - Math.PI / 6), end.y - length * Math.sin(angle - Math.PI / 6));
        context.lineTo(end.x, end.y); context.lineTo(end.x - length * Math.cos(angle + Math.PI / 6), end.y - length * Math.sin(angle + Math.PI / 6)); context.stroke();
      }
    }
    context.restore();
  }
}

// A random, non-sensitive handle distinguishes this tab from another browser tab.
// Same-origin host frames can participate; cross-origin hosts safely fall back to manual selection.
export function registerCaptureSurface(scope = globalThis) {
  let host, registration;
  try {
    host = scope.top || scope;
    if (host.location.origin !== scope.location.origin || !host.navigator.mediaDevices?.setCaptureHandleConfig) return null;
    registration = host.__mjPrototypeCaptureSurface;
    if (!registration) {
      registration = { handle: `prototype-${scope.crypto.randomUUID()}`, count: 0 };
      host.navigator.mediaDevices.setCaptureHandleConfig({ handle: registration.handle, exposeOrigin: false, permittedOrigins: [scope.location.origin] });
      host.__mjPrototypeCaptureSurface = registration;
    }
    registration.count++;
  } catch { return null; }
  return {
    region(track, canvas, element) {
      try {
        if (track.getCaptureHandle?.()?.handle !== registration.handle || !element) return null;
        const bounds = element.getBoundingClientRect(), clip = locationClip(element);
        if (!clip) return null;
        const left = Math.max(bounds.left, clip.x), top = Math.max(bounds.top, clip.y);
        const rect = { x:left, y:top, right:Math.min(bounds.right,clip.x+clip.width), bottom:Math.min(bounds.bottom,clip.y+clip.height) };
        let x = rect.x, y = rect.y, current = scope;
        let right = Math.min(current.innerWidth, rect.right), bottom = Math.min(current.innerHeight, rect.bottom);
        x = Math.max(0, x); y = Math.max(0, y);
        while (current !== host) {
          const frame = current.frameElement, frameRect = frame.getBoundingClientRect();
          // Nonuniform transforms cannot be mapped safely by adding offsets.
          if (Math.abs(frameRect.width - frame.offsetWidth) > 1 || Math.abs(frameRect.height - frame.offsetHeight) > 1) return null;
          x += frameRect.x + frame.clientLeft; right += frameRect.x + frame.clientLeft;
          y += frameRect.y + frame.clientTop; bottom += frameRect.y + frame.clientTop;
          current = current.parent;
          x = Math.max(0, x); y = Math.max(0, y); right = Math.min(current.innerWidth, right); bottom = Math.min(current.innerHeight, bottom);
        }
        if (right <= x || bottom <= y) return null;
        return clampRegion({ x: x * canvas.width / host.innerWidth, y: y * canvas.height / host.innerHeight, width: (right - x) * canvas.width / host.innerWidth, height: (bottom - y) * canvas.height / host.innerHeight }, canvas.width, canvas.height);
      } catch { return null; }
    },
    release() {
      if (--registration.count === 0 && host.__mjPrototypeCaptureSurface === registration) {
        try { host.navigator.mediaDevices.setCaptureHandleConfig({}); } catch { /* host has navigated */ }
        delete host.__mjPrototypeCaptureSurface;
      }
    },
  };
}
