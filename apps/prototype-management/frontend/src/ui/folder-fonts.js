import postcss from 'postcss';
import valueParser from 'postcss-value-parser';

const descriptorNames = {
  'font-style': 'style', 'font-weight': 'weight', 'font-stretch': 'stretch', 'unicode-range': 'unicodeRange',
  'font-feature-settings': 'featureSettings', 'font-variation-settings': 'variationSettings', 'font-display': 'display',
  'ascent-override': 'ascentOverride', 'descent-override': 'descentOverride', 'line-gap-override': 'lineGapOverride',
};
export const FONT_MARKER = '--mj-folder-font-';

// Only simple, unconditional faces are deferred. Unrecognised/nested rules keep
// the existing eager resource path rather than changing their CSS semantics.
export function deferFolderFonts(text, base, root) {
  if (!/@font-face\b/i.test(text)) return text;
  let tree;
  try { tree = postcss.parse(text); } catch { return text; }
  let index = 0;
  tree.walkAtRules(/^font-face$/i, rule => {
    if (rule.parent.type !== 'root') return;
    const declarations = {}, descriptors = {}, sources = [];
    for (const node of rule.nodes || []) {
      if (node.type === 'comment') continue;
      if (node.type !== 'decl' || node.important || node.prop in declarations || !['src', 'font-family', ...Object.keys(descriptorNames)].includes(node.prop)) return;
      declarations[node.prop] = node.value;
    }
    const family = declarations['font-family']?.trim().replace(/^(['"])(.*)\1$/, '$2');
    if (!family || !declarations.src || Object.values(declarations).some(value => /var\(|env\(/i.test(value))) return;
    let supported = true;
    const nodes = valueParser(declarations.src).nodes;
    for (const node of nodes) {
      if (node.type === 'space' || node.type === 'comment' || node.type === 'div' && node.value === ',') continue;
      if (node.type !== 'function') { supported = false; break; }
      const name = node.value.toLowerCase(), value = valueParser.stringify(node.nodes).trim().replace(/^(['"])(.*)\1$/, '$2');
      if (name === 'local') sources.push({ local: value });
      else if (name === 'url') {
        try { const target = new URL(value, base); if (target.origin !== root) { supported = false; break; } sources.push({ url: target.href }); }
        catch { supported = false; break; }
      } else if (name !== 'format') { supported = false; break; }
    }
    if (!supported || !sources.length) return;
    for (const [name, key] of Object.entries(descriptorNames)) if (declarations[name]) descriptors[key] = declarations[name];
    const record = { family, descriptors, sources };
    if (descriptors.stretch && descriptors.stretch !== 'normal' || descriptors.style && !['normal', 'italic'].includes(descriptors.style)) return;
    // The full stable key prevents collisions between different stylesheets.
    const identity = base + ':' + index++ + ':' + JSON.stringify(record);
    let hash = 2166136261;
    for (const char of identity) hash = Math.imul(hash ^ char.charCodeAt(0), 16777619) >>> 0;
    const replacement = postcss.rule({ selector: ':root' });
    replacement.append(postcss.decl({ prop: FONT_MARKER + hash.toString(16), value: '"' + encodeURIComponent(JSON.stringify(record)).replaceAll("'", '%27') + '"' }));
    rule.replaceWith(replacement);
  });
  return tree.toString();
}
