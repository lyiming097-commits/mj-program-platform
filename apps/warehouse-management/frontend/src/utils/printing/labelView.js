import JsBarcode from 'jsbarcode';
import {labelPrintLayout} from './labelData.js';
import {labelPrintStyle} from './styles.js';
import {openPrintWindow, printReady, bindPrint} from './window.js';

export function printBarcodeLabel(label, options = {}) {
  const layout = labelPrintLayout(label, options);
  const session = openPrintWindow(label.code, labelPrintStyle(layout), 'width=720,height=520');
  if (!session) return false;
  const {append, sheet, doc, message} = session;
  sheet.classList.add('label-sheet');
  append('p', `${label.type} · ${layout.width}×${layout.height}mm · ${label.scene || ''}`, session.controls);
  if (layout.warning) append('p', layout.warning, session.controls);
  append('div', label.companyName, sheet).className = 'label-company';
  append('div', label.target, sheet).className = 'label-target';
  const barcode = append('div', '', sheet); barcode.className = 'barcode';
  let error = '';
  try {
    const svg = doc.createElementNS('http://www.w3.org/2000/svg', 'svg');
    JsBarcode(svg, label.code, {format:'CODE128',displayValue:true,font:'sans-serif',fontSize:12,height:32,width:1,margin:10});
    svg.setAttribute('preserveAspectRatio', 'xMidYMid meet'); barcode.append(svg);
  } catch { error = '条码内容无法编码为 CODE128，请核对条码规则；未登记打印。'; }
  const ready = printReady(session).then(valid => {
    if (!valid) return false;
    if (error || sheet.scrollHeight > sheet.clientHeight + 1 || barcode.clientHeight < 12) {
      message.textContent = error || '标签内容超出当前尺寸，请在条码规则中调整标签尺寸；未登记打印。';
      message.setAttribute('role', 'alert'); options.onResult?.({ok:false,message:message.textContent}); return false;
    }
    return true;
  });
  bindPrint(session, options.register, {...options,ready,label:true});
  // Preserve the independent label registration path and direct-print behavior.
  if (options.register) ready.then(valid => {if (valid && !session.view.closed) session.print.click();});
  session.view.focus(); return true;
}
