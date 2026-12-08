import {documentPrintData} from './printing/documentData.js';
import {documentPrintStyle} from './printing/styles.js';
import {openPrintWindow, printReady, bindPrint} from './printing/window.js';
import {renderDocument} from './printing/documentView.js';
export {documentPrintData} from './printing/documentData.js';

export function previewWarehouseDocument(record, kind, register, options = {}) {
  const data = documentPrintData(record, kind);
  const session = openPrintWindow(`${data.title} ${record.number || record.documentNo || ''}`, documentPrintStyle(data.orientation));
  if (!session) return false;
  renderDocument(session, record, kind, data);
  bindPrint(session, register, {...options, initialCount:record.printCount, ready:printReady(session)});
  session.view.focus();
  return true;
}
