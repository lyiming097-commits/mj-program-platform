import { layoutStandardContract, CONTRACT_PAGE, CONTRACT_STYLE } from './standard-contract-layout.js';

export const contractFont = (size, bold = false) => `${bold ? 'bold ' : ''}${size}px "ProcurementContractSong", serif`;
let fontReady;
function loadContractFont() {
  if (!fontReady) fontReady = (async () => {
    const font = new FontFace('ProcurementContractSong', `url("${import.meta.env.BASE_URL}assets/fonts/contract-songti.woff2")`);
    await font.load();
    document.fonts.add(font);
  })().catch(error => {
    fontReady = undefined;
    throw new Error('合同字体加载失败，请重试', { cause: error });
  });
  return fontReady;
}

/** One template and one set of measured pages for every system-generated contract. */
export async function renderStandardContract(data) {
  await loadContractFont();
  const measureContext = document.createElement('canvas').getContext('2d');
  const pages = layoutStandardContract(data, (value, size, bold) => {
    measureContext.font = contractFont(size, bold); return measureContext.measureText(value).width;
  });
  const canvases = pages.map(items => {
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(CONTRACT_PAGE.width * CONTRACT_STYLE.scale);
    canvas.height = Math.round(CONTRACT_PAGE.height * CONTRACT_STYLE.scale);
    const ctx = canvas.getContext('2d');
    ctx.scale(canvas.width / CONTRACT_PAGE.width, canvas.height / CONTRACT_PAGE.height);
    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, CONTRACT_PAGE.width, CONTRACT_PAGE.height); ctx.textBaseline = 'top';
    for (const item of items) {
      ctx.save();
      if (item.type === 'text') {
        ctx.font = contractFont(item.size, item.bold); ctx.fillStyle = item.color;
        ctx.letterSpacing = `${item.letterSpacing || 0}px`;
        ctx.textAlign = item.align || 'left'; ctx.fillText(item.text, item.x, item.y);
      } else {
        ctx.strokeStyle = item.color; ctx.lineWidth = item.lineWidth;
        if (item.type === 'rect') ctx.strokeRect(item.x, item.y, item.width, item.height);
        else { ctx.beginPath(); ctx.moveTo(item.x, item.y); ctx.lineTo(item.endX, item.endY); ctx.stroke(); }
      }
      ctx.restore();
    }
    return canvas;
  });
  return canvases.length === 1 ? canvases[0] : canvases;
}
