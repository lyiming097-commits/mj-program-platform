import { parse } from '@babel/parser';
import traverseModule from '@babel/traverse';
import generateModule from '@babel/generator';
import { VISITOR_KEYS, getBindingIdentifiers, isReferenced } from '@babel/types';

const traverse = traverseModule.default || traverseModule;
const generate = generateModule.default || generateModule;
const globals = new Set(['window', 'document', 'self', 'globalThis', 'top', 'parent']);
const tracked = new Set([...globals, 'location']);
const property = node => node.computed ? node.property.type === 'StringLiteral' ? node.property.value : '' : node.property.name;
function member(node) {
  if (!['MemberExpression', 'OptionalMemberExpression'].includes(node.type) || node.object.type !== 'Identifier') return null;
  const name = property(node), object = node.object.name;
  if (name === 'location' && globals.has(object)) return { name: object, text: '__folderLocation' };
  if (['URL', 'baseURI', 'documentURI'].includes(name) && object === 'document') return { name: object, text: '__folderLocation.href' };
  return null;
}

// Only build Babel scopes when a navigation candidate can actually be shadowed.
// Source edits keep large minified libraries intact, including their comments.
export function transformFolderScript(code) {
  if (!/location|URL|baseURI|documentURI|\\u/.test(code)) return code;
  try {
    const ast = parse(code, { sourceType: 'unambiguous', allowReturnOutsideFunction: true });
    const candidates = [], bindings = new Set(), assigned = new WeakSet();
    let complex = false;
    function assignmentTargets(node, pattern = false) {
      if (!node) return;
      if (node.type === 'Identifier') {
        if (node.name === 'location') { assigned.add(node); if (pattern) complex = true; }
        return;
      }
      if (node.type === 'ObjectPattern') for (const item of node.properties) assignmentTargets(item.type === 'RestElement' ? item.argument : item.value, true);
      else if (node.type === 'ArrayPattern') for (const item of node.elements) assignmentTargets(item, true);
      else if (node.type === 'AssignmentPattern') assignmentTargets(node.left, pattern);
      else if (node.type === 'RestElement') assignmentTargets(node.argument, pattern);
    }
    function bind(node) {
      if (node) for (const name of Object.keys(getBindingIdentifiers(node))) if (tracked.has(name)) bindings.add(name);
    }
    function walk(node, parent, grandparent, key) {
      if (!node) return;
      if (['AssignmentExpression', 'ForInStatement', 'ForOfStatement'].includes(node.type)) assignmentTargets(node.left);
      if (node.type === 'VariableDeclarator') bind(node.id);
      else if (/^(?:Function|ArrowFunction|ObjectMethod|ClassMethod|ClassPrivateMethod)/.test(node.type)) { bind(node.id); for (const param of node.params || []) bind(param); }
      else if (node.type === 'ClassDeclaration' || node.type === 'ClassExpression') bind(node.id);
      else if (node.type === 'CatchClause') bind(node.param);
      else if (/^Import.*Specifier$/.test(node.type)) bind(node.local);
      if (node.type === 'WithStatement' || node.type === 'CallExpression' && node.callee.type === 'Identifier' && node.callee.name === 'eval') complex = true;
      const target = member(node);
      if (target) candidates.push({ node, ...target });
      if (node.type === 'Identifier' && node.name === 'location' && (isReferenced(node, parent, grandparent) || assigned.has(node))) {
        // Shorthand and destructuring need Babel's precise reference semantics.
        if (parent?.shorthand || grandparent?.type === 'ObjectPattern' || parent?.type === 'ArrayPattern') complex = true;
        candidates.push({ node, name: 'location', text: '__folderLocation' });
      }
      for (const childKey of VISITOR_KEYS[node.type] || []) {
        const value = node[childKey];
        if (Array.isArray(value)) { for (const child of value) walk(child, node, parent, childKey); }
        else walk(value, node, parent, childKey);
      }
    }
    walk(ast);
    if (!candidates.length) return code;
    if (!complex && candidates.every(candidate => !bindings.has(candidate.name))) {
      const edits = candidates.sort((a, b) => a.node.start - b.node.start || b.node.end - a.node.end), accepted = [];
      let end = -1;
      for (const edit of edits) if (edit.node.start >= end) { accepted.push(edit); end = edit.node.end; }
      for (const edit of accepted.reverse()) code = code.slice(0, edit.node.start) + edit.text + code.slice(edit.node.end);
      return code;
    }
    let changed = false;
    traverse(ast, {
      'MemberExpression|OptionalMemberExpression'(path) {
        const target = member(path.node);
        if (!target || path.scope.hasBinding(target.name)) return;
        path.replaceWith(target.text.endsWith('.href')
          ? { type: 'MemberExpression', object: { type: 'Identifier', name: '__folderLocation' }, property: { type: 'Identifier', name: 'href' }, computed: false }
          : { type: 'Identifier', name: '__folderLocation' });
        changed = true; path.skip();
      },
      Identifier(path) {
        if (path.node.name !== 'location' || path.scope.hasBinding('location')) return;
        if (path.isReferencedIdentifier() || assigned.has(path.node)) {
          path.replaceWith({ type: 'Identifier', name: '__folderLocation' }); changed = true; path.skip();
        }
      },
    });
    return changed ? generate(ast, { retainLines: true, comments: true }).code : code;
  } catch (error) { throw new Error('原型脚本无法解析：' + error.message); }
}
