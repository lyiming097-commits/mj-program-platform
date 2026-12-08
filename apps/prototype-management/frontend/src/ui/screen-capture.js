import { clampRegion, cropCanvas } from './capture-canvas.js';
import { fixWebmDuration } from '@fix-webm-duration/fix';

export const CAPTURE_LIMITS = Object.freeze({ durationMs: 5 * 60 * 1000, bytes: 100 * 1024 * 1024 });
const VIDEO_TYPES = ['video/webm;codecs=vp8', 'video/webm', 'video/mp4;codecs=avc1.42E01E', 'video/mp4'];

export function captureClient(scope = globalThis) {
  const ua = scope.navigator?.userAgent || '';
  if (/DingTalk/i.test(ua)) return '钉钉';
  if (/wxwork/i.test(ua)) return '企业微信';
  if (/MicroMessenger/i.test(ua)) return '微信';
  if (/Electron|\bWebView\b|;\s*wv\b/i.test(ua)) return '当前客户端';
  return '';
}

export function captureBrowserHint(scope = globalThis) {
  const client = captureClient(scope);
  return client ? `${client}内置浏览器可能无法弹出屏幕共享窗口。若点击后没有选择窗口，请复制页面地址，在独立的桌面 Chrome／Edge 中打开；也可手动上传截图与视频。` : '';
}

function capturePolicyBlocked(scope) {
  const policy = scope.document?.permissionsPolicy || scope.document?.featurePolicy;
  try {
    const known = !policy?.features || policy.features().includes('display-capture');
    return known && policy?.allowsFeature?.('display-capture') === false;
  } catch { return false; }
}

export function captureCapability(mode = 'screenshot', scope = globalThis) {
  if (!scope.isSecureContext) return '截屏和录屏需要 HTTPS 或 localhost，请使用安全地址访问。';
  if (!scope.navigator?.mediaDevices?.getDisplayMedia && captureClient(scope)) return `${captureClient(scope)}内置浏览器未提供屏幕采集能力，请复制页面地址，在独立的桌面 Chrome／Edge 中打开，或手动上传截图与视频。`;
  if (!scope.navigator?.mediaDevices?.getDisplayMedia) return '当前浏览器不支持屏幕采集，请使用桌面 Chrome／Edge，或手动上传截图与视频。';
  if (capturePolicyBlocked(scope)) return '当前页面策略禁止屏幕采集，请联系管理员。';
  if (mode === 'recording' && !VIDEO_TYPES.some(type => scope.MediaRecorder?.isTypeSupported?.(type))) return '当前浏览器不支持可用的录屏格式，请使用桌面 Chrome／Edge，或手动上传视频。';
  return '';
}

function captureFailure(error, scope, requestState) {
  if (capturePolicyBlocked(scope)) return '当前页面策略禁止屏幕采集，请联系管理员。';
  if (['NotAllowedError', 'PermissionDeniedError', 'SecurityError', 'NotSupportedError'].includes(error?.name)) {
    const client = captureClient(scope);
    if (client) return `${client}内置浏览器未允许屏幕共享，可能未提供共享选择窗口；未采集内容。请复制页面地址，在独立的桌面 Chrome／Edge 中打开，或手动上传截图与视频。`;
    if (requestState.activation === false) return '浏览器要求在当前页面直接点击截屏或录屏，请回到页面后重新点击。';
    return '浏览器或系统未允许屏幕共享，未采集内容。请重新选择共享画面；若未出现选择窗口，请在独立的桌面 Chrome／Edge 中打开，并检查系统屏幕录制权限。';
  }
  if (error?.name === 'InvalidStateError') return '当前页面未处于可采集状态，请切回此页面并直接点击截屏或录屏。';
  if (error?.name === 'NotReadableError') return '无法读取所选画面，请检查系统屏幕录制权限或重新选择来源。';
  if (error?.name === 'NotFoundError') return '未找到可共享的屏幕或窗口，请在桌面浏览器中重试，或手动上传截图与视频。';
  return error?.message || '屏幕采集失败，请重试。';
}

// Copy only the application page, never the iframe URL or login credentials.
export function capturePageAddress(scope = globalThis) {
  try {
    const url = new URL(scope.location.href);
    if (!['http:', 'https:'].includes(url.protocol)) return '';
    url.username = url.password = '';
    const clean = params => {
      for (const key of [...params.keys()]) {
        if (/token|password|secret|credential|authorization|(?:login|auth|sso).*(?:code|ticket)/i.test(key) || /^(?:access|refresh|code|ticket|state|auth|pwd|session|session_id|sessionid)$/i.test(key)) params.delete(key);
      }
    };
    clean(url.searchParams);
    const hash = url.hash.slice(1), query = hash.indexOf('?');
    if (query >= 0) { const params = new URLSearchParams(hash.slice(query + 1)); clean(params); url.hash = hash.slice(0, query) + (params.size ? `?${params}` : ''); }
    else if (/^[^/=?]+=/u.test(hash)) { const params = new URLSearchParams(hash); clean(params); url.hash = params.toString(); }
    return url.href;
  } catch { return ''; }
}

export function captureClock(milliseconds) {
  const seconds = Math.floor(milliseconds / 1000);
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
}

function filename(prefix, extension) {
  const now = new Date(), pad = value => String(value).padStart(2, '0');
  return `${prefix}_${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}_${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}.${extension}`;
}

function readyVideo(video, stream, signal) {
  return new Promise((resolve, reject) => {
    let timer, settled = false;
    const finish = error => {
      if (settled) return;
      settled = true;
      clearTimeout(timer); video.removeEventListener('loadeddata', loaded); video.removeEventListener('error', failed);
      signal.removeEventListener('abort', aborted);
      error ? reject(error) : resolve();
    };
    const loaded = () => { if (video.videoWidth && video.videoHeight) finish(); };
    const failed = () => finish(new Error('无法读取共享画面，请重新选择采集来源。'));
    const aborted = () => finish(new DOMException('已取消采集', 'AbortError'));
    if (signal.aborted) { aborted(); return; }
    signal.addEventListener('abort', aborted, { once: true });
    video.addEventListener('loadeddata', loaded); video.addEventListener('error', failed);
    timer = setTimeout(() => finish(new Error('共享画面未就绪，请重新选择采集来源。')), 15000);
    video.muted = true; video.playsInline = true; video.srcObject = stream;
    video.play().then(loaded, failed);
  });
}

// Wait for frames produced after the selection overlay has left the page.
function freshVideoFrame(video, signal) {
  return new Promise((resolve, reject) => {
    let frame, timer, count = 0;
    const finish = error => {
      clearTimeout(timer);
      if (frame !== undefined) video.cancelVideoFrameCallback?.(frame);
      signal.removeEventListener('abort', aborted);
      error ? reject(error) : resolve();
    };
    const aborted = () => finish(new DOMException('已取消采集', 'AbortError'));
    if (signal.aborted) { aborted(); return; }
    signal.addEventListener('abort', aborted, { once: true });
    if (video.requestVideoFrameCallback) {
      const next = () => { if (++count >= 2) finish(); else frame = video.requestVideoFrameCallback(next); };
      frame = video.requestVideoFrameCallback(next);
      timer = setTimeout(() => finish(new Error('共享画面没有继续更新，请重新选择录屏来源。')), 5000);
    } else timer = setTimeout(() => finish(), 200);
  });
}

// Browser sharing chrome can briefly change source dimensions just after approval.
// Establish a stable source before presenting coordinates to the user.
function stableVideoSize(video, signal) {
  return new Promise((resolve, reject) => {
    let width = video.videoWidth, height = video.videoHeight, stableSince = performance.now();
    const started = stableSince;
    const finish = error => { clearInterval(timer); signal.removeEventListener('abort', aborted); error ? reject(error) : resolve(); };
    const aborted = () => finish(new DOMException('已取消采集', 'AbortError'));
    const timer = setInterval(() => {
      const now = performance.now();
      if (width !== video.videoWidth || height !== video.videoHeight) { width = video.videoWidth; height = video.videoHeight; stableSince = now; }
      if (width && height && now - stableSince >= 400) finish();
      else if (now - started >= 3000) finish(new Error('共享画面尺寸尚未稳定，请重新选择采集来源。'));
    }, 50);
    signal.addEventListener('abort', aborted, { once: true });
    if (signal.aborted) aborted();
  });
}

// The browser chooser cannot be programmatically dismissed. Generation checks
// stop a late stream immediately when its owner has left or cancelled.
export function createScreenCapture({ onChange = () => {}, limits = CAPTURE_LIMITS, now = () => performance.now(), scope = globalThis, selectRegion, annotateScreenshot, afterSelection } = {}) {
  let generation = 0, session = null, sharing = null;
  let state = { phase: 'idle', mode: '', elapsedMs: 0, bytes: 0, error: '', reason: '', sharing: false };
  const update = patch => { state = { ...state, ...patch }; onChange({ ...state }); };
  const current = active => session === active && active.generation === generation && !active.abort.signal.aborted;
  // The shared source belongs to this preview; recorders and canvases belong to
  // one capture. Finishing or cancelling a capture must not revoke the source.
  function stopOutput(active) {
    clearInterval(active.drawTimer);
    active.output?.getTracks().forEach(track => track.stop());
  }
  function releaseSharing(source = sharing) {
    if (!source) return;
    for (const [track, handler] of source.listeners) track.removeEventListener('ended', handler);
    source.listeners = [];
    source.stream.getTracks().forEach(track => track.stop());
    if (sharing === source) { sharing = null; update({ sharing: false }); }
  }
  function endSharing() {
    releaseSharing();
    const active = session;
    if (!active || !current(active)) return;
    if (state.phase === 'recording') stop();
    else if (state.phase !== 'finalizing' && !(active.mode === 'screenshot' && active.frozen)) cancel();
  }
  function retainSharing(active) {
    const source = { stream: active.stream, listeners: [] };
    active.source = sharing = source;
    for (const track of source.stream.getVideoTracks()) {
      const ended = () => { if (sharing === source) endSharing(); };
      track.addEventListener('ended', ended); source.listeners.push([track, ended]);
    }
    update({ sharing: true });
  }
  function release(active) {
    clearTimeout(active.timer); clearInterval(active.tick);
    scope.document?.removeEventListener('visibilitychange', active.checkTime);
    scope.removeEventListener?.('focus', active.checkTime);
    stopOutput(active);
    // A cancelled chooser may deliver after its capture was released. Such a
    // stream was never adopted by the preview and must be stopped immediately.
    if (!active.source) active.stream?.getTracks().forEach(track => track.stop());
    if (active.video) { active.video.removeEventListener('resize', active.resized); active.video.pause(); active.video.srcObject = null; active.video.remove(); }
    if (active.recorder) {
      active.recorder.ondataavailable = active.recorder.onstop = active.recorder.onerror = null;
      if (active.recorder.state !== 'inactive') active.recorder.stop();
    }
    for (const canvas of [active.snapshot, active.cropped, active.canvas]) if (canvas) canvas.width = canvas.height = 0;
    active.parts = [];
  }
  function cancel() {
    ++generation;
    const active = session; session = null;
    if (active) {
      active.abort.abort();
      release(active); active.resolve?.(null);
    }
    update({ phase: 'idle', mode: '', elapsedMs: 0, bytes: 0, error: '', reason: '' });
  }
  function dispose() { cancel(); releaseSharing(); }
  function stop(reason = '') {
    const active = session;
    if (!active || !current(active) || state.phase !== 'recording') return;
    active.duration = Math.max(1, now() - active.started);
    update({ phase: 'finalizing', elapsedMs: active.duration, reason });
    clearInterval(active.tick); clearTimeout(active.timer);
    // Some browsers mark the recorder inactive before dispatching track.ended;
    // its queued data/stop events still complete the same recording.
    if (active.recorder.state !== 'inactive') active.recorder.stop();
    stopOutput(active);
  }
  async function start(mode) {
    if (state.phase !== 'idle') return null;
    const unsupported = captureCapability(mode, scope);
    if (unsupported) { update({ error: unsupported }); return null; }
    const active = { generation: ++generation, mode, abort: new AbortController(), parts: [], bytes: 0 };
    session = active;
    const requestState = { activation: scope.navigator?.userActivation?.isActive };
    try {
      const requestPatch = { mode, error: '', reason: '', bytes: 0, elapsedMs: 0 };
      if (sharing && sharing.stream.getVideoTracks().some(track => track.readyState === 'live')) {
        active.source = sharing; active.stream = sharing.stream;
        update({ ...requestPatch, phase: 'capturing' });
      } else {
        releaseSharing();
        // Request before UI callbacks or awaits to retain the original click's
        // user activation. Reused live sources do not need another chooser.
        const request = scope.navigator.mediaDevices.getDisplayMedia({
          video: mode === 'recording' ? { width: { ideal: 1920, max: 1920 }, height: { ideal: 1080, max: 1080 }, frameRate: { ideal: 30, max: 30 } } : true,
          audio: false, preferCurrentTab: true,
        });
        update({ ...requestPatch, phase: 'choosing' });
        active.stream = await request;
        if (!current(active)) { active.stream.getTracks().forEach(track => track.stop()); return null; }
        active.stream.getAudioTracks().forEach(track => { track.stop(); active.stream.removeTrack(track); });
        const tracks = active.stream.getVideoTracks();
        if (!tracks.length || tracks[0].readyState === 'ended') throw new Error('未取得可用的共享画面，请重新选择。');
        retainSharing(active);
      }
      if (!current(active)) return null;
      const tracks = active.stream.getVideoTracks();
      let recordingStream = active.stream;
      if (mode === 'screenshot' || selectRegion) {
        update({ phase: 'capturing' });
        active.video = scope.document.createElement('video');
        await readyVideo(active.video, active.stream, active.abort.signal);
        if (selectRegion && mode === 'recording') await stableVideoSize(active.video, active.abort.signal);
        if (!current(active)) return null;
        const canvas = active.snapshot = scope.document.createElement('canvas');
        canvas.width = active.video.videoWidth; canvas.height = active.video.videoHeight;
        const context = canvas.getContext('2d');
        if (!context) throw new Error('当前浏览器无法生成截图，请手动上传。');
        context.drawImage(active.video, 0, 0);
        const captureHandle = tracks[0].getCaptureHandle?.();
        active.frozen = mode === 'screenshot';
        let region = { x: 0, y: 0, width: canvas.width, height: canvas.height };
        if (selectRegion) {
          update({ phase: 'selecting' });
          const selected = await selectRegion({ canvas, captureHandle, track: tracks[0], signal: active.abort.signal, mode });
          if (!current(active) || !selected) return null;
          region = clampRegion(selected, canvas.width, canvas.height);
        }
        if (mode === 'screenshot') {
          const cropped = active.cropped = cropCanvas(canvas, region);
          let blob;
          if (annotateScreenshot) {
            update({ phase: 'annotating' });
            blob = await annotateScreenshot({ canvas: cropped, signal: active.abort.signal });
            if (!current(active) || !blob) return null;
          } else blob = await new Promise(resolve => cropped.toBlob(resolve, 'image/png'));
          if (!current(active)) return null;
          if (!blob?.size) throw new Error('截图生成失败，请重新截屏。');
          return new File([blob], filename('截屏', 'png'), { type: 'image/png' });
        }
        if (region.width < 2 || region.height < 2) throw new Error('录屏区域宽高至少为 2 像素，请重新选择。');
        update({ phase: 'preparing' });
        await afterSelection?.();
        // The chooser must be gone from the captured tab before encoding starts.
        await freshVideoFrame(active.video, active.abort.signal);
        if (!current(active)) return null;
        if (active.video.videoWidth !== canvas.width || active.video.videoHeight !== canvas.height) throw new Error('共享画面尺寸已变化，请重新选择录屏区域。');
        const output = active.canvas = scope.document.createElement('canvas');
        output.width = region.width; output.height = region.height;
        if (!output.captureStream) throw new Error('当前浏览器不支持区域录屏，请使用桌面 Chrome／Edge，或手动上传。');
        const outputContext = output.getContext('2d');
        if (!outputContext) throw new Error('当前浏览器无法生成区域录像，请手动上传。');
        const draw = () => {
          if (!current(active)) return;
          if (active.video.videoWidth !== canvas.width || active.video.videoHeight !== canvas.height) {
            stop('共享画面尺寸已变化，录屏已结束；请重新选择区域。'); return;
          }
          outputContext.drawImage(active.video, region.x, region.y, region.width, region.height, 0, 0, output.width, output.height);
        };
        active.resized = () => { if (state.phase === 'recording') draw(); };
        active.video.addEventListener('resize', active.resized);
        draw(); recordingStream = active.output = output.captureStream(30);
        active.drawTimer = setInterval(draw, 1000 / 30);
      }
      const mimeType = VIDEO_TYPES.find(type => scope.MediaRecorder.isTypeSupported(type));
      active.recorder = new scope.MediaRecorder(recordingStream, { mimeType, videoBitsPerSecond: 2500000 });
      const completed = new Promise((resolve, reject) => {
        active.resolve = resolve;
        active.recorder.ondataavailable = event => {
          if (!current(active) || !event.data?.size) return;
          // Keep complete chunks only; do not create an oversized attachment.
          // Reserve a small amount for the WebM duration metadata.
          if (active.bytes + event.data.size > limits.bytes - Math.min(16384, limits.bytes / 100)) {
            active.sizeLimit = true; active.keepDuration = active.lastChunkDuration; stop('已达到 100 MB 上限，录屏已自动结束。'); return;
          }
          active.parts.push(event.data); active.lastChunkDuration = Math.max(1, now() - active.started); active.bytes += event.data.size; update({ bytes: active.bytes });
          if (active.bytes >= limits.bytes) stop('已达到 100 MB 上限，录屏已自动结束。');
        };
        active.recorder.onerror = () => reject(new Error('录屏发生错误，请重新录制。'));
        active.recorder.onstop = async () => {
          try {
            if (!current(active)) { resolve(null); return; }
            if (!active.duration) { active.duration = Math.max(1, now() - active.started); update({ phase: 'finalizing' }); stopOutput(active); }
            let blob = new Blob(active.parts, { type: active.recorder.mimeType || mimeType }); active.parts = [];
            if (!blob.size) throw new Error(active.sizeLimit ? '单段录屏超过大小限制，请缩短录制时间后重试。' : '录屏内容为空，请重新录制。');
            const webm = blob.type.startsWith('video/webm');
            if (webm) blob = await fixWebmDuration(blob, active.keepDuration || active.duration, { logger: false });
            if (blob.size > limits.bytes) throw new Error('录屏超过大小限制，请缩短录制时间后重试。');
            resolve(current(active) ? new File([blob], filename('录屏', webm ? 'webm' : 'mp4'), { type: blob.type }) : null);
          } catch (error) { reject(error); }
        };
      });
      active.started = now(); active.recorder.start(1000);
      update({ phase: 'recording' });
      active.checkTime = () => {
        if (!current(active) || state.phase !== 'recording') return;
        const elapsedMs = now() - active.started; update({ elapsedMs });
        if (elapsedMs >= limits.durationMs) stop('已达到 5 分钟上限，录屏已自动结束。');
      };
      active.tick = setInterval(active.checkTime, 250);
      active.timer = setTimeout(active.checkTime, limits.durationMs);
      scope.document.addEventListener('visibilitychange', active.checkTime);
      scope.addEventListener?.('focus', active.checkTime);
      return await completed;
    } catch (error) {
      if (current(active) && error?.name !== 'AbortError') update({ error: captureFailure(error, scope, requestState) });
      return null;
    } finally {
      release(active);
      if (current(active)) { session = null; update({ phase: 'idle' }); }
    }
  }
  return { start, stop, cancel, endSharing, dispose, get state() { return { ...state }; } };
}
