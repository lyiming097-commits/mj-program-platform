// Defer the original source until the sandbox's picker can register the child.
// The following script runs synchronously before the prototype's next script;
// DOM-string/template insertion is also covered by the picker's observer.
export function deferSrcdocFrame(node, edits) {
  if (node.tagName !== 'iframe') return false;
  const source = node.attrs?.find(attribute => attribute.name === 'srcdoc');
  const location = node.sourceCodeLocation;
  const attribute = location?.attrs?.srcdoc;
  if (!source || !attribute) return false;
  const escaped = source.value.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;');
  edits.push([attribute.startOffset, attribute.endOffset, `srcdoc="" data-preview-srcdoc="${escaped}"`]);
  edits.push([location.endOffset, location.endOffset, '<script>window.__mjElementPicker?.prepareStatic(document.currentScript.previousElementSibling);document.currentScript.remove();</script>']);
  return true;
}
