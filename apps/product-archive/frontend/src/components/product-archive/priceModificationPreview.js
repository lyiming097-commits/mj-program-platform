// Only the workspace preview instantiates this store. It has no network or persistence.
import { emptyPriceScopes, pricePeopleScopes, canonicalPriceScopes, resolvePriceScopeMembers } from "./priceWorkflowScopes.js";
const PRICE_KEYS = ["bomPrice", "a0Factor", "a1Factor", "a1Approved", "salespersonFactor", "dealerFactor", "budgetFactor", "marketFactor"];
const clone = value => structuredClone(value);

function number(value) {
  if (value === "" || value === null || value === undefined) return "";
  const result = Number(value);
  if (typeof value === "boolean" || !Number.isFinite(result) || Math.abs(result) > 999999999999.99) throw new Error("价格及系数必须是有效数字");
  if (result !== Number(result.toFixed(2))) throw new Error("价格及系数最多保留两位小数");
  return result;
}

function priceRevision(product) {
  return JSON.stringify([product.productDomain, PRICE_KEYS.map(key => {
    const value = product.priceInfo?.[key];
    try { return number(value); } catch { return { raw: value }; }
  })]);
}

export function createPriceModificationPreview({ editable, visible, isAdmin, userId = () => "", fieldVisible = () => true, domainAccess = () => true }) {
  const sources = new Map();
  const published = new Map();
  const drafts = new Map();
  const releases = [];
  const submissions = new Map();
  const stageKey = (id, stage) => `${stage}:${id}`;
  let settingsRevision = "";
  let ownerScopes = Object.fromEntries(["modification", "validation", "approval"].map(stage => [stage, emptyPriceScopes()]));
  let releaseRecipientScopes = emptyPriceScopes();
  let peopleDirectory = { departments: [], employees: [] };
  let sequence = 0;
  const revision = () => `preview-price-${++sequence}`;
  const mayEdit = (product, keys) => keys.every(key => editable(product, key));

  function updatedRemarks(existing, stage, payload) {
    const result = clone(existing || {});
    if (!Object.hasOwn(payload, "remark")) return result;
    if (typeof payload.remark !== "string" || [...payload.remark].length > 2000 || payload.remark.includes("\0")) throw new Error("备注须为不超过2000字的文本");
    const text = payload.remark.trim();
    if (text === (result[stage]?.text || "")) return result;
    if (text) result[stage] = { text, authorId: userId(), authorName: "当前登录账号", updatedAt: new Date().toISOString() };
    else delete result[stage];
    return result;
  }
  const sameRemarks = (a, b) => JSON.stringify(a || {}) === JSON.stringify(b || {});

  function current(productId) {
    const id = String(productId);
    const source = sources.get(id);
    if (!source) throw new Error("请先加载该产品");
    const override = published.get(id);
    if (!override || override.sourceRevision !== source.revision) return clone(source);
    return { ...clone(source), revision: override.revision, priceInfo: { ...clone(source.priceInfo || {}), ...override.priceInfo } };
  }

  function applyProduct(product) {
    sources.set(String(product.id), clone(product));
    return current(product.id);
  }

  function state(productId) {
    const product = current(productId);
    const draft = drafts.get(String(productId));
    const active = draft && draft.status !== "published";
    const changes = active ? draft.priceInfo : {};
    const canEdit = canOperate("modification") && PRICE_KEYS.some(key => editable(product, key));
    const canManage = canEdit && mayEdit(product, Object.keys(changes));
    const sourceChanged = Boolean(active && draft.baseRevision !== priceRevision(product));
    return {
      productId: product.id, revision: draft?.revision || "", status: draft?.status || "none",
      remarks: clone(active ? draft.remarks || {} : {}),
      reviewReady: Boolean(active && draft.reviewReady),
      priceInfo: Object.fromEntries(Object.entries(changes).filter(([key]) => visible(product, key))),
      sourceChanged, canEdit: canEdit && (!sourceChanged || canManage) && draft?.status !== "submitted",
      canSubmit: Boolean(active && Object.keys(changes).length && canManage && !sourceChanged && draft.status === "draft"),
      canWithdraw: Boolean(active && canManage && draft.status === "submitted"),
      canDiscard: Boolean(active && canManage && draft.status === "draft"),
      canPublish: false,
    };
  }

  function list(products) {
    return { ok: true, items: products.map(product => state(product.id)) };
  }

  function markedModificationIds() {
    return [...drafts].filter(([id, draft]) => draft.status !== "published" && draft.reviewReady && domainAccess(current(id))).map(([id]) => id);
  }

  function write(productId, payload, action = "save") {
    const id = String(productId);
    const product = current(id);
    const previous = drafts.get(id);
    if (payload.revision !== (previous?.revision || "")) throw new Error("价格草稿已被更新，请刷新后核对");
    if (payload.productRevision !== product.revision) throw new Error("正式产品已更新，请刷新后核对");
    const active = previous && previous.status !== "published";
    let draft = previous ? clone(previous) : null;
    if (!canOperate("modification") || !domainAccess(product)) throw new Error("没有价格修改的操作权限");
    if (action === "save") {
      if (Object.hasOwn(payload, "confirmSourceChange") && typeof payload.confirmSourceChange !== "boolean") throw new Error("请明确确认是否已核对最新正式价格");
      const prices = payload.priceInfo || {};
      if (!prices || typeof prices !== "object" || Array.isArray(prices) || (!Object.keys(prices).length && !Object.hasOwn(payload, "remark")) || Object.keys(prices).some(key => !PRICE_KEYS.includes(key))) throw new Error("只能保存可编辑的价格及系数字段");
      if (!mayEdit(product, Object.keys(prices)) || !PRICE_KEYS.some(key => editable(product, key))) throw new Error("没有相应价格字段的编辑权限");
      if (active && draft.status === "submitted") throw new Error("价格已提交发布，请先撤回再编辑");
      if (Object.keys(prices).length && active && draft.baseRevision !== priceRevision(product)) {
        if (!mayEdit(product, Object.keys(draft.priceInfo))) throw new Error("没有全部草稿价格字段的编辑权限，无法重新核对");
        if (payload.confirmSourceChange !== true || Object.keys(draft.priceInfo).some(key => !Object.hasOwn(prices, key))) throw new Error("请在价格修改中编辑，核对最新正式价格后保存草稿");
      }
      const changes = active ? { ...draft.priceInfo } : {};
      for (const [key, raw] of Object.entries(prices)) {
        const value = number(raw);
        if (value === number(product.priceInfo?.[key])) delete changes[key];
        else changes[key] = value;
      }
      const remarks = updatedRemarks(active ? draft.remarks : {}, "modification", payload);
      draft = { reviewReady: Boolean(active && previous.reviewReady), status: "draft", baseRevision: active && !Object.keys(prices).length ? draft.baseRevision : priceRevision(product), priceInfo: changes, remarks, revision: revision() };
      drafts.set(id, draft);
    } else {
      if (["submit", "withdraw", "publish"].includes(action)) throw new Error("请通过发版提交和发版核验统一处理");
      if (action !== "discard" || !active) throw new Error("没有待处理的价格草稿");
      if (!PRICE_KEYS.some(key => editable(product, key)) || !mayEdit(product, Object.keys(draft.priceInfo))) throw new Error("没有该价格草稿的操作权限");
      drafts.delete(id);
    }
    return { ok: true, modification: state(id), ...(action === "publish" ? { item: current(id) } : {}) };
  }

  function snapshot(product, changes, remarks = {}) {
    const before = Object.fromEntries([...PRICE_KEYS, "bomLink", "costDescription"].map(key => [key, product.priceInfo?.[key] ?? ""]));
    const metadata = Object.fromEntries(["name", "shortName", "model", "kingdeeCode", "levelTwo", "category", "levelFour", "lifecycle", "imageThumb", "imageTone", "customFields"].map(key => [key, clone(product[key] ?? "")]));
    return { ...metadata, productId: product.id, productDomain: product.productDomain, before, after: { ...before, ...clone(changes) }, changedKeys: Object.keys(changes), remarks: clone(remarks) };
  }

  function visibleSnapshot(item) {
    const product = { id: item.productId, productDomain: item.productDomain };
    const result = clone(item);
    for (const key of ["name", "shortName", "model", "kingdeeCode", "levelTwo", "category", "levelFour", "lifecycle"]) if (!fieldVisible(product, key)) result[key] = "";
    if (!fieldVisible(product, "imageData")) { delete result.imageThumb; delete result.imageTone; }
    if (result.customFields && typeof result.customFields === "object") result.customFields = Object.fromEntries(Object.entries(result.customFields).filter(([key]) => fieldVisible(product, `customFields.${key}`)));
    for (const side of ["before", "after"]) result[side] = Object.fromEntries(Object.entries(result[side]).filter(([key]) => visible(product, key)));
    result.changedKeys = result.changedKeys.filter(key => visible(product, key));
    return result;
  }

  const sameChanges = (left, right) => Object.keys(left).length === Object.keys(right).length
    && Object.entries(left).every(([key, value]) => Object.hasOwn(right, key) && number(value) === number(right[key]));

  function checkHandoff(id, stage, incoming, incomingRemarks = {}) {
    const target = submissions.get(stageKey(id, stage));
    if (target?.locallyEdited && (Object.keys(target.priceInfo).length || target.remarks?.[stage]) && (!sameChanges(target.priceInfo, incoming) || !sameRemarks(target.remarks, incomingRemarks))) {
      const label = stage === "validation" ? "价格校验" : "价格审核";
      const action = stage === "validation" ? "提交审核" : "发版";
      throw new Error(`产品 #${id} 的${label}已有本阶段保存的修改或备注。请由该阶段负责人核对，${action}或重置价格、清空本阶段备注并保存后再重新提交；本批次尚未提交。`);
    }
  }

  function submissionCandidates(productDomain) {
    if (!canOperate("modification")) throw new Error("没有价格修改的操作权限");
    const items = [];
    for (const [id, draft] of drafts) {
      const product = current(id);
      const previous = submissions.get(stageKey(id, "validation")) || submissions.get(stageKey(id, "approval"));
      if (!domainAccess(product) || product.productDomain !== productDomain || draft.status === "published" || !draft.reviewReady) continue;
      if (!PRICE_KEYS.some(key => editable(product, key)) || !mayEdit(product, [...Object.keys(draft.priceInfo), ...Object.keys(previous?.priceInfo || {})])) continue;
      items.push({ ...visibleSnapshot(snapshot(product, draft.priceInfo, draft.remarks)), revision: draft.revision, productRevision: product.revision,
        submissionRevision: previous?.revision || "", sourceChanged: draft.baseRevision !== priceRevision(product), reviewReady: true });
    }
    return { ok: true, productDomain, items };
  }

  function submitRelease(payload) {
    const candidates = submissionCandidates(payload.productDomain).items;
    if (!candidates.length || !Array.isArray(payload.items) || candidates.length !== payload.items.length) throw new Error("待提交修改已变化，请重新加载核对");
    const expected = new Map(payload.items.map(item => [String(item.productId), item]));
    if (expected.size !== candidates.length) throw new Error("发版提交数据无效");
    for (const item of candidates) {
      const entry = expected.get(String(item.productId));
      if (!entry || item.sourceChanged || ["revision", "productRevision", "submissionRevision"].some(key => entry[key] !== item[key])) throw new Error("价格或提交内容已变化，请重新加载核对");
      for (const stage of ["validation", "approval"]) checkHandoff(String(item.productId), stage, drafts.get(String(item.productId)).priceInfo, drafts.get(String(item.productId)).remarks);
    }
    for (const item of candidates) {
      const id = String(item.productId);
      const draft = drafts.get(id);
      submissions.delete(stageKey(id, "approval"));
      draft.reviewReady = false; draft.revision = revision();
      submissions.set(stageKey(id, "validation"), { priceInfo: clone(draft.priceInfo), draftPriceInfo: clone(draft.priceInfo), remarks: clone(draft.remarks || {}), draftRemarks: clone(draft.remarks || {}), stage: "validation", source: "upstream", reviewReady: true, locallyEdited: false, baseRevision: draft.baseRevision, draftRevision: draft.revision,
        revision: revision(), submittedBy: userId(), submittedByName: "当前登录账号", submittedAt: new Date().toISOString() });
    }
    return { ok: true, submittedCount: candidates.length };
  }

  function selectReview(productId, payload) {
    const id = String(productId), stage = payload.stage, action = payload.action || "include";
    const product = current(id);
    if (!["modification", "validation", "approval"].includes(stage) || !canOperate(stage) || !domainAccess(product)) throw new Error("没有该价格阶段的操作权限");
    if (!["include", "exclude"].includes(action)) throw new Error("提交汇总操作无效");
    const store = stage === "modification" ? drafts : submissions, key = stage === "modification" ? id : stageKey(id, stage);
    const old = store.get(key), active = old && (stage !== "modification" || old.status !== "published");
    if (payload.revision !== (old?.revision || "") || payload.productRevision !== product.revision) throw new Error("价格或备注已变化，请重新加载核对后再提交");
    if (!PRICE_KEYS.some(key => editable(product, key)) || !mayEdit(product, Object.keys(active ? old.priceInfo : {}))) throw new Error("没有全部变动价格字段的编辑权限");
    if (action === "exclude") {
      if (!active) throw new Error("该产品已不在提交汇总中，请重新加载");
      if (old.reviewReady) store.set(key, { ...old, reviewReady: false, revision: revision() });
    } else {
      if (stage === "modification" && ["validation", "approval"].some(target => !mayEdit(product, Object.keys(submissions.get(stageKey(id, target))?.priceInfo || {})))) throw new Error("没有全部下级已保存价格字段的编辑权限");
      if (active && old.baseRevision !== priceRevision(product)) throw new Error("请先编辑，核对最新正式价格并保存后再提交");
      if (!active || !old.reviewReady) store.set(key, {
        priceInfo: {}, remarks: {}, source: "direct", stage, draftPriceInfo: {}, draftRemarks: {}, draftRevision: "",
        submittedBy: userId(), submittedByName: "当前登录账号", submittedAt: new Date().toISOString(),
        ...(active ? old : {}), status: "draft", baseRevision: priceRevision(product), reviewReady: true, revision: revision(),
      });
    }
    return { ok: true, reviewReady: action === "include", ...(stage === "modification" ? { modification: state(id) } : {}) };
  }

  function canOperate(stage) {
    const scopes = ownerScopes[stage];
    return isAdmin() || (Object.values(scopes).some(rows => rows.length)
      ? resolvePriceScopeMembers(scopes, peopleDirectory).some(row => row.id === userId()) : stage === "modification");
  }

  function workflowSettings() {
    const members = Object.fromEntries(Object.entries({ ...ownerScopes, release: releaseRecipientScopes }).map(([stage, scopes]) => [stage, resolvePriceScopeMembers(scopes, peopleDirectory)]));
    const people = stage => members[stage].map(({ id, name }) => ({ id, name }));
    return { ok: true, revision: settingsRevision, owners: Object.fromEntries(Object.keys(ownerScopes).map(stage => [stage, people(stage)])),
      releaseRecipients: people("release"), ownerScopes: clone(ownerScopes), releaseRecipientScopes: clone(releaseRecipientScopes), members,
      canConfigure: isAdmin(), canOperate: Object.fromEntries(Object.keys(ownerScopes).map(stage => [stage, canOperate(stage)])) };
  }

  function saveWorkflowSettings(payload, employees, orgRevision, departments = []) {
    if (!isAdmin()) throw new Error("只有系统管理员可以设置阶段负责人或发版通知人");
    const scoped = Object.hasOwn(payload, "scopes");
    const isRelease = payload.stage === "release" || Object.hasOwn(payload, "releaseRecipients");
    const keys = ["revision", "orgRevision", ...(scoped ? ["stage", "scopes"] : [isRelease ? "releaseRecipients" : "owners"])];
    if (Object.keys(payload).length !== keys.length || keys.some(key => !Object.hasOwn(payload, key))) throw new Error("人员配置数据无效");
    if (payload.revision !== settingsRevision) throw new Error("人员配置已更新，请重新加载并核对");
    if (!Number.isInteger(payload.orgRevision) || payload.orgRevision !== orgRevision) throw new Error("组织架构已更新，请重新加载并核对人员配置");
    const directory = { departments, employees };
    let pending;
    if (scoped) {
      if (![...Object.keys(ownerScopes), "release"].includes(payload.stage)) throw new Error("人员配置阶段无效");
      pending = { [payload.stage]: payload.scopes };
    } else {
      if (!isRelease && (!payload.owners || Object.keys(payload.owners).length !== 3 || Object.keys(ownerScopes).some(key => !Object.hasOwn(payload.owners, key)))) throw new Error("请设置三个阶段的负责人");
      const people = new Map(employees.map(row => [String(row.userId || row.id), row]));
      pending = {};
      for (const [stage, ids] of Object.entries(isRelease ? { release: payload.releaseRecipients } : payload.owners)) {
        if (!Array.isArray(ids) || ids.length > 100 || new Set(ids).size !== ids.length || ids.some(id => typeof id !== "string" || !id || !people.has(id))) throw new Error("配置中包含已失效或重复的人员，请重新选择");
        const previous = stage === "release" ? releaseRecipientScopes : ownerScopes[stage];
        if (previous.departments.length || previous.excludedEmployees.length) throw new Error("人员配置已包含部门或剔除规则，请刷新页面后重新配置");
        pending[stage] = pricePeopleScopes(ids.map(id => ({ id })));
      }
    }
    const normalized = Object.fromEntries(Object.entries(pending).map(([stage, scopes]) => [stage, canonicalPriceScopes(scopes, directory)]));
    for (const [stage, scopes] of Object.entries(normalized)) {
      if (stage === "release") releaseRecipientScopes = scopes;
      else ownerScopes[stage] = scopes;
    }
    peopleDirectory = JSON.parse(JSON.stringify(directory));
    settingsRevision = revision();
    return workflowSettings();
  }

  function pendingQueue(stage, productIds = null, source = null) {
    if (!["validation", "approval"].includes(stage)) throw new Error("价格阶段无效");
    if (source !== null && source !== "upstream") throw new Error("价格来源筛选无效");
    const items = [];
    const ids = productIds === null ? [...sources.keys()] : productIds.map(String);
    for (const id of ids) {
      if (!sources.has(id)) continue;
      const product = current(id), submitted = submissions.get(stageKey(id, stage));
      if ((!submitted?.reviewReady && productIds === null) || !domainAccess(product)) continue;
      if (source && submitted?.source !== source) continue;
      const changes = submitted?.priceInfo || {};
      items.push({ ...visibleSnapshot(snapshot(product, changes, submitted?.remarks || {})), revision: submitted?.revision || "",
        productRevision: product.revision, sourceChanged: Boolean(submitted && submitted.baseRevision !== priceRevision(product)), stage,
        pending: Boolean(submitted), source: submitted?.source || "", reviewReady: Boolean(submitted?.reviewReady),
        canEdit: canOperate(stage) && PRICE_KEYS.some(key => editable(product, key)) && mayEdit(product, Object.keys(changes)),
        submittedBy: submitted?.submittedBy || "", submittedByName: submitted?.submittedByName || "", submittedAt: submitted?.submittedAt || "" });
    }
    return { ok: true, stage, items };
  }

  const pendingRelease = () => pendingQueue("approval");

  function saveQueue(productId, payload) {
    const id = String(productId);
    const product = current(id), previous = submissions.get(stageKey(id, payload.stage));
    if (!["validation", "approval"].includes(payload.stage) || !canOperate(payload.stage) || !domainAccess(product)) throw new Error("没有该价格阶段的操作权限");
    if (payload.revision !== (previous?.revision || "") || payload.productRevision !== product.revision) throw new Error("价格或阶段内容已变化，请重新加载核对");
    const prices = payload.priceInfo || {};
    if (Object.hasOwn(payload, "confirmSourceChange") && typeof payload.confirmSourceChange !== "boolean") throw new Error("请明确确认是否已核对最新正式价格");
    if (!prices || typeof prices !== "object" || Array.isArray(prices) || (!Object.keys(prices).length && !Object.hasOwn(payload, "remark")) || Object.keys(prices).some(key => !PRICE_KEYS.includes(key))) throw new Error("只能编辑价格及系数字段");
    if (!PRICE_KEYS.some(key => editable(product, key)) || !mayEdit(product, [...Object.keys(prices), ...Object.keys(previous?.priceInfo || {})])) throw new Error("没有全部变动价格字段的编辑权限");
    if (Object.keys(prices).length && previous && previous.baseRevision !== priceRevision(product) && (payload.confirmSourceChange !== true || Object.keys(previous?.priceInfo || {}).some(key => !Object.hasOwn(prices, key)))) throw new Error("请对照最新正式价格，编辑并确认核对后保存");
    const merged = { ...(previous?.priceInfo || {}), ...Object.fromEntries(Object.entries(prices).map(([key, value]) => [key, number(value)])) };
    const changes = Object.keys(prices).length ? Object.fromEntries(Object.entries(merged).filter(([key, value]) => number(value) !== number(product.priceInfo?.[key]))) : clone(previous?.priceInfo || {});
    const remarks = updatedRemarks(previous?.remarks, payload.stage, payload);
    if (!previous && !Object.keys(changes).length && !Object.keys(remarks).length) return { ok: true };
    submissions.set(stageKey(id, payload.stage), { stage: payload.stage, source: "direct", reviewReady: false, draftPriceInfo: {}, draftRevision: "",
      submittedBy: userId(), submittedByName: "当前登录账号", submittedAt: new Date().toISOString(),
      ...previous, remarks, locallyEdited: previous?.locallyEdited || !sameChanges(changes, previous?.priceInfo || {}) || !sameRemarks(remarks, previous?.remarks), priceInfo: changes, baseRevision: previous && !Object.keys(prices).length ? previous.baseRevision : priceRevision(product), revision: revision() });
    return { ok: true };
  }

  function advanceRelease(payload) {
    if (!canOperate("validation")) throw new Error("没有价格校验的操作权限");
    const items = pendingQueue("validation").items;
    if (!items.length || !Array.isArray(payload.items) || payload.items.length !== items.length) throw new Error("待校验内容已变化，请重新加载核对");
    const expected = new Map(payload.items.map(item => [String(item.productId), item]));
    if (expected.size !== items.length) throw new Error("提交审核数据无效");
    for (const item of items) {
      const entry = expected.get(String(item.productId));
      if (!entry || item.sourceChanged || ["revision", "productRevision"].some(key => entry[key] !== item[key])) throw new Error("价格或校验内容已变化，请重新加载核对");
      if (!item.canEdit) throw new Error("没有全部变动价格字段的编辑权限");
      checkHandoff(String(item.productId), "approval", submissions.get(stageKey(String(item.productId), "validation")).priceInfo, submissions.get(stageKey(String(item.productId), "validation")).remarks);
    }
    for (const item of items) {
      const id = String(item.productId);
      submissions.set(stageKey(id, "approval"), { ...submissions.get(stageKey(id, "validation")), stage: "approval", source: "upstream", reviewReady: true, locallyEdited: false, revision: revision() });
      submissions.delete(stageKey(id, "validation"));
    }
    return { ok: true, submittedCount: items.length };
  }

  const releaseSummary = ({ products, ...summary }) => ({ ...summary, productCount: products.length });
  function releaseHistory(productDomain, page = 1) {
    if (!domainAccess({ productDomain })) throw new Error("没有该产品域的管理权限");
    const rows = releases.filter(row => row.productDomain === productDomain).reverse();
    const totalPages = Math.max(1, Math.ceil(rows.length / 20));
    const selectedPage = Math.max(1, Math.min(page, totalPages));
    return { ok: true, items: rows.slice((selectedPage - 1) * 20, selectedPage * 20).map(releaseSummary), total: rows.length, page: selectedPage, totalPages };
  }

  function releaseDetail(id) {
    const release = releases.find(row => String(row.id) === String(id));
    if (!release) throw new Error("价格版本不存在");
    if (!domainAccess({ productDomain: release.productDomain })) throw new Error("没有该产品域的管理权限");
    return { ok: true, release: { ...releaseSummary(release), products: release.products.map(visibleSnapshot) } };
  }

  function publishRelease(payload) {
    if (!canOperate("approval")) throw new Error("没有价格审核的操作权限");
    const pending = pendingRelease().items;
    if (!pending.length || !Array.isArray(payload.items) || pending.length !== payload.items.length) throw new Error("待核验内容已变化，请重新加载核验");
    const expected = new Map(payload.items.map(item => [String(item.productId), item]));
    if (expected.size !== pending.length) throw new Error("待核验产品数据无效");
    const changes = new Map();
    const grouped = new Map();
    // Validate the complete batch before mutating any product, draft or queue entry.
    for (const item of pending) {
      const id = String(item.productId);
      const entry = expected.get(id);
      if (!entry || item.sourceChanged || entry.revision !== item.revision || entry.productRevision !== item.productRevision) throw new Error("价格或提交内容已变化，请重新加载核验");
      const prices = entry.priceInfo;
      if (!prices || typeof prices !== "object" || Array.isArray(prices) || Object.keys(prices).some(key => !PRICE_KEYS.includes(key))) throw new Error("只能核验可编辑的价格及系数字段");
      const product = current(id);
      const merged = { ...submissions.get(stageKey(id, "approval")).priceInfo, ...prices };
      if (!PRICE_KEYS.some(key => editable(product, key)) || !mayEdit(product, Object.keys(merged))) throw new Error("没有相应价格字段的编辑权限");
      const normalized = Object.fromEntries(Object.entries(merged).map(([key, value]) => [key, number(value)]));
      const changed = Object.fromEntries(Object.entries(normalized).filter(([key, value]) => value !== number(product.priceInfo?.[key])));
      changes.set(id, changed);
      if (Object.keys(changed).length) {
        const rows = grouped.get(product.productDomain) || [];
        rows.push(snapshot(product, changed, submissions.get(stageKey(id, "approval")).remarks));
        grouped.set(product.productDomain, rows);
      }
    }
    for (const item of pending) {
      const id = String(item.productId);
      const draft = drafts.get(id);
      const submitted = submissions.get(stageKey(id, "approval"));
      const original = current(id);
      const changed = changes.get(id);
      if (Object.keys(changed).length) published.set(id, { sourceRevision: sources.get(id).revision,
        revision: revision(), priceInfo: { ...(published.get(id)?.priceInfo || {}), ...changed } });
      if (draft) {
        const remaining = {};
        if (draft.status !== "published" && draft.revision !== submitted.draftRevision) {
          for (const key of PRICE_KEYS) {
            const latest = draft.priceInfo[key] ?? original.priceInfo?.[key] ?? "";
            const submittedValue = submitted.draftPriceInfo[key] ?? original.priceInfo?.[key] ?? "";
            if (number(latest) !== number(submittedValue) && number(latest) !== number(current(id).priceInfo?.[key])) remaining[key] = latest;
          }
        }
        const remarks = draft.status !== "published" && !sameRemarks(draft.remarks, submitted.draftRemarks) ? clone(draft.remarks || {}) : {};
        drafts.set(id, { priceInfo: remaining, remarks, reviewReady: Boolean(draft.reviewReady), baseRevision: priceRevision(current(id)), revision: revision(), status: Object.keys(remaining).length || Object.keys(remarks).length || draft.reviewReady ? "draft" : "published" });
      }
      submissions.delete(stageKey(id, "approval"));
    }
    const publishedReleases = [];
    for (const [productDomain, products] of grouped) {
      const release = { id: releases.length + 1, version: `V${String(releases.length + 1).padStart(4, "0")}`, productDomain,
        publishedBy: userId(), publishedByName: "当前登录账号", publishedAt: new Date().toISOString(), products };
      releases.push(release);
      publishedReleases.push(releaseSummary(release));
    }
    return { ok: true, release: publishedReleases[0] || null, releases: publishedReleases, publishedCount: [...changes.values()].filter(item => Object.keys(item).length).length };
  }

  return { selectReview, applyProduct, list, markedModificationIds, write, submissionCandidates, submitRelease, pendingRelease, releaseHistory, releaseDetail, publishRelease, workflowSettings, saveWorkflowSettings, pendingQueue, saveQueue, advanceRelease };
}
