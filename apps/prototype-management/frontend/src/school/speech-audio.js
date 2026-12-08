import workletUrl from './speech-recorder.worklet.js?url&no-inline';

export const SAMPLE_RATE = 16000;
export const MAX_RECORDING_SECONDS = 60;
export const MAX_SAMPLES = SAMPLE_RATE * MAX_RECORDING_SECONDS;

export async function captureMicrophone(stream, onSamples, onError) {
  const AudioContext = window.AudioContext || window.webkitAudioContext;
  const context = new AudioContext({ sampleRate: SAMPLE_RATE });
  let source, node, gain, closed = false, flush;
  const ended = () => { if (!closed) onError(new Error('话筒连接已断开，请重新连接后重试。')); };
  function close() {
    if (closed) return;
    closed = true; flush?.();
    node?.disconnect(); source?.disconnect(); gain?.disconnect();
    if (node) { node.port.onmessage = null; node.port.close(); }
    context.onstatechange = null;
    stream.getTracks().forEach(track => { track.removeEventListener('ended', ended); track.stop(); });
    void context.close().catch(() => {});
  }
  try {
    await context.audioWorklet.addModule(workletUrl);
    if (!stream.active) throw new Error('话筒已关闭。');
    node = new AudioWorkletNode(context, 'proposal-speech-recorder', { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1] });
    node.port.onmessage = event => {
      if (closed) return;
      if (event.data === 'flushed') flush?.();
      else if (event.data instanceof ArrayBuffer) onSamples(new Int16Array(event.data));
    };
    node.onprocessorerror = () => onError(new Error('录音中断，请检查话筒后重试。'));
    context.onstatechange = () => { if (!closed && context.state === 'suspended') onError(new Error('录音已暂停，请保持当前页面在前台后重试。')); };
    source = context.createMediaStreamSource(stream); gain = context.createGain(); gain.gain.value = 0;
    source.connect(node); node.connect(gain); gain.connect(context.destination);
    stream.getAudioTracks().forEach(track => track.addEventListener('ended', ended));
    await context.resume();
    return {
      abort: close,
      async stop() {
        if (closed) return;
        await new Promise(resolve => {
          const timer = setTimeout(resolve, 250);
          flush = () => { clearTimeout(timer); resolve(); };
          node.port.postMessage('flush');
        });
        close();
      },
    };
  } catch (error) { close(); throw error; }
}

export function wavBlob(chunks) {
  const samples = chunks.reduce((count, chunk) => count + chunk.length, 0);
  const buffer = new ArrayBuffer(44 + samples * 2), view = new DataView(buffer);
  const text = (offset, value) => [...value].forEach((char, index) => view.setUint8(offset + index, char.charCodeAt(0)));
  text(0, 'RIFF'); view.setUint32(4, 36 + samples * 2, true); text(8, 'WAVE'); text(12, 'fmt ');
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, SAMPLE_RATE, true); view.setUint32(28, SAMPLE_RATE * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true); text(36, 'data'); view.setUint32(40, samples * 2, true);
  let offset = 44;
  for (const chunk of chunks) {
    for (const sample of chunk) {
      view.setInt16(offset, sample, true);
      offset += 2;
    }
  }
  return new Blob([buffer], { type: 'audio/wav' });
}
