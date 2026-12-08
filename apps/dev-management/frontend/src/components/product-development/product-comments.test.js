import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  PRODUCT_COMMENT_POLL_INTERVAL_MS,
  mergeProductComments,
  normalizeProductCommentAcceptors,
  productCommentBadgeText,
  productCommentCountMap,
  productCommentKey,
  productCommentTargetForNode,
  productCommentTotalForTree,
} from "../../data/product-comments.js";
import {
  fitRequirementMapStatsFontSize,
  REQUIREMENT_MAP_STATS_MAX_FONT_SIZE,
  REQUIREMENT_MAP_STATS_MIN_FONT_SIZE,
} from "./requirement-mind-map-stats.js";
import { clampProductCommentPosition, positionProductCommentBeside } from "./product-comment-position.js";
import { createProductCommentDraftStore } from "../../data/product-comment-drafts.js";

const apiSource = readFileSync(new URL("../../api/dev-management.js", import.meta.url), "utf8");
const requirementsSource = readFileSync(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
const customWorkspaceSource = readFileSync(new URL("./CustomProductTreesWorkspace.vue", import.meta.url), "utf8");
const canvasSource = readFileSync(new URL("./RequirementMindMapCanvas.vue", import.meta.url), "utf8");
const popoverSource = readFileSync(new URL("./ProductCommentPopover.vue", import.meta.url), "utf8");
const countSource = readFileSync(new URL("./useProductCommentCounts.js", import.meta.url), "utf8");
const statsSource = readFileSync(new URL("./RequirementMindMapStats.vue", import.meta.url), "utf8");
const stylesSource = readFileSync(new URL("../../styles.css", import.meta.url), "utf8");

test("comment keys, counts and compact badge labels are stable", () => {
  assert.equal(productCommentKey("archive", 12), "archive:12");
  assert.equal(productCommentKey("custom", "9"), "custom:9");
  assert.equal(productCommentKey("archive", 0), "");
  assert.equal(productCommentBadgeText(0), "0");
  assert.equal(productCommentBadgeText(99), "99");
  assert.equal(productCommentBadgeText(100), "99+");
  assert.deepEqual(productCommentCountMap([
    { productSource: "archive", productId: 12, count: 3, revision: "3:18:pending" },
    { productSource: "custom", productId: 9, count: 4, revision: "4:22:accepted" },
  ]), {
    "archive:12": { count: 3, revision: "3:18:pending" },
    "custom:9": { count: 4, revision: "4:22:accepted" },
  });
});

test("tree comment totals follow the current source tree and deduplicate product targets", () => {
  const archiveProduct = {
    id: "archive-product",
    kind: "product",
    product: { productArchiveId: 12 },
    catalogChildren: [],
  };
  const customProduct = {
    id: "custom-product",
    kind: "product",
    productSource: "custom",
    customScopeNodeId: 9,
    catalogChildren: [],
  };
  const countMap = productCommentCountMap([
    { productSource: "archive", productId: 12, count: 3 },
    { productSource: "custom", productId: 9, count: 4 },
  ]);
  const currentTree = {
    kind: "root",
    catalogChildren: [
      archiveProduct,
      {
        kind: "directory",
        catalogChildren: [{ ...archiveProduct }, customProduct],
      },
    ],
  };

  assert.deepEqual(productCommentTargetForNode(archiveProduct), {
    key: "archive:12",
    productSource: "archive",
    productId: 12,
  });
  assert.deepEqual(productCommentTargetForNode(customProduct), {
    key: "custom:9",
    productSource: "custom",
    productId: 9,
  });
  assert.equal(productCommentTargetForNode({ kind: "directory", id: 12 }), null);
  assert.equal(productCommentTotalForTree(currentTree, countMap), 7);
  assert.equal(productCommentTotalForTree({ ...currentTree, catalogChildren: [customProduct] }, countMap), 4);
  assert.equal(productCommentTotalForTree(null, countMap), 0);
});

test("catalog statistics font size shrinks only when its measured content overflows", () => {
  assert.equal(REQUIREMENT_MAP_STATS_MAX_FONT_SIZE, 10);
  assert.equal(REQUIREMENT_MAP_STATS_MIN_FONT_SIZE, 7);
  assert.equal(fitRequirementMapStatsFontSize(150, 160), 10);
  assert.equal(fitRequirementMapStatsFontSize(200, 160), 8);
  assert.equal(fitRequirementMapStatsFontSize(400, 160), 7);
  assert.equal(fitRequirementMapStatsFontSize(0, 160), 10);
  assert.equal(fitRequirementMapStatsFontSize(180, 160, 9), 8);
  assert.equal(fitRequirementMapStatsFontSize(0, 160, 9), 9);
});

test("comment pages merge without duplicates and remain chronological", () => {
  const merged = mergeProductComments(
    [{ id: 3, createdAt: "2026-09-11T03:00:00Z" }],
    [
      { id: 2, createdAt: "2026-09-11T02:00:00Z" },
      { id: 3, createdAt: "2026-09-11T03:00:00Z", content: "new" },
      { id: 1, createdAt: "2026-09-11T01:00:00Z" },
    ],
  );
  assert.deepEqual(merged.map((item) => item.id), [1, 2, 3]);
  assert.equal(merged[2].content, "new");
});

test("comment drafts survive a refresh within a tab and remain scoped to session and product", () => {
  const values = new Map();
  const storage = {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  };
  const first = createProductCommentDraftStore(() => storage);
  first.save("session-1:user-1::direct", "archive:12", "第一行\n第二行");
  first.save("session-1:user-1::direct", "custom:12", "另一产品草稿");
  const refreshed = createProductCommentDraftStore(() => storage);
  assert.equal(refreshed.load("session-1:user-1::direct", "archive:12"), "第一行\n第二行");
  assert.equal(refreshed.load("session-1:user-1::direct", "custom:12"), "另一产品草稿");
  assert.equal(refreshed.load("session-2:user-2::direct", "archive:12"), "");
  assert.equal(refreshed.load("session-1:user-1:actor:proxy", "archive:12"), "");
  refreshed.save("session-1:user-1::direct", "archive:12", "");
  assert.equal(createProductCommentDraftStore(() => storage).load("session-1:user-1::direct", "archive:12"), "");
  assert.equal(first.load("", "archive:12"), "");
});

test("comment drafts keep an in-memory fallback when session storage is unavailable", () => {
  const unavailable = createProductCommentDraftStore(() => { throw new Error("Storage blocked"); });
  unavailable.save("session-1", "archive:12", "未发送草稿");
  assert.equal(unavailable.load("session-1", "archive:12"), "未发送草稿");
  unavailable.save("session-1", "archive:12", "");
  assert.equal(unavailable.load("session-1", "archive:12"), "");
});

test("both product directories pass the login session identity through to comment drafts", () => {
  assert.match(requirementsSource, /loginSessionIdentityKey\(props\.session\)/);
  assert.equal(requirementsSource.match(/:draft-identity="commentDraftIdentity"/g)?.length, 2);
  assert.match(customWorkspaceSource, /:draft-identity="draftIdentity"/);
  assert.match(canvasSource, /:draft-identity="draftIdentity"/);
  assert.match(canvasSource, /watch\(\(\) => props\.draftIdentity,[\s\S]*?closeProductComments\(\{ restoreFocus: false \}\)/);
});

test("multiple acceptors normalize and legacy single-acceptor fields remain compatible", () => {
  assert.deepEqual(normalizeProductCommentAcceptors({
    acceptors: [
      { userId: "handler-1", name: "第一受理人", acceptedAt: "2026-09-14T01:00:00Z" },
      { userId: "handler-2", name: "", acceptedAt: "2026-09-14T02:00:00Z" },
    ],
  }), [
    { userId: "handler-1", name: "第一受理人", acceptedAt: "2026-09-14T01:00:00Z" },
    { userId: "handler-2", name: "handler-2", acceptedAt: "2026-09-14T02:00:00Z" },
  ]);
  assert.deepEqual(normalizeProductCommentAcceptors({
    acceptedByUserId: "legacy-handler",
    acceptedByName: "历史受理人",
    acceptedAt: "2026-09-11T01:00:00Z",
  }), [{
    userId: "legacy-handler",
    name: "历史受理人",
    acceptedAt: "2026-09-11T01:00:00Z",
  }]);
  assert.deepEqual(normalizeProductCommentAcceptors({}), []);
});

test("API contract exposes per-comment acceptance and completion", () => {
  assert.match(apiSource, /getProductCommentCounts[\s\S]*product-comments\/counts/);
  assert.match(apiSource, /listProductComments[\s\S]*pageSize/);
  assert.match(apiSource, /createProductComment[\s\S]*productSource[\s\S]*productId[\s\S]*content/);
  assert.match(apiSource, /deleteProductComment[\s\S]*apiDelete/);
  assert.match(apiSource, /acceptProductComment[\s\S]*product-comments\/\$\{Number\(id\)\}\/accept/);
  assert.match(apiSource, /completeProductComment[\s\S]*product-comments\/\$\{Number\(id\)\}\/complete/);
  assert.match(apiSource, /isOwn: item\.isOwn === true/);
  assert.match(apiSource, /status: acceptors\.length \|\| item\.status === "accepted"/);
  assert.match(apiSource, /normalizeProductCommentAcceptors\(item\)/);
  assert.match(apiSource, /acceptors,/);
  assert.match(apiSource, /acceptedByName:/);
  assert.match(apiSource, /canAccept: item\.canAccept === true/);
  assert.match(apiSource, /canComplete: item\.canComplete === true/);
  assert.match(apiSource, /revision: String/);
  assert.doesNotMatch(apiSource, /acknowledgeProductComments|confirmedThroughCommentId|unconfirmedCount/);
});

test("count polling pauses when hidden, resumes immediately and rejects stale responses", () => {
  assert.equal(PRODUCT_COMMENT_POLL_INTERVAL_MS, 60_000);
  assert.match(countSource, /document\.visibilityState === "visible"/);
  assert.match(countSource, /visibilitychange/);
  assert.match(countSource, /syncPolling\(\{ refresh: document\.visibilityState === "visible" \}\)/);
  assert.match(countSource, /sequence !== requestSequence/);
  assert.match(countSource, /counts\.value = productCommentCountMap/);
  assert.match(countSource, /function revisionFor/);
});

test("comment totals and product badges use the shared gold color with a light badge surface", () => {
  assert.match(canvasSource, /class="requirement-map-comment-badge/);
  assert.match(canvasSource, /v-if="showComments && \(productCommentCount\(data\) > 0 \|\| productCommentCountError\(data\)\)"/);
  assert.match(canvasSource, /<MessageCircle[\s\S]*productCommentBadgeText/);
  assert.match(canvasSource, /productCommentCountError\(data\) \? "!"/);
  assert.match(canvasSource, /条留言，打开留言/);
  assert.match(canvasSource, /:comment-revision=/);
  assert.match(canvasSource, /@click\.stop="openProductComments/);
  assert.match(canvasSource, /event\.key !== "Tab"[\s\S]*event\.shiftKey[\s\S]*data\.selected !== true/);
  assert.match(canvasSource, /action\.id === "add-product-comment"[\s\S]*focusComposer: true/);
  assert.match(canvasSource, /productCommentBadge\(data\) \|\| trigger \|\| canvasNodeAction\(data\.id\)/);
  assert.match(canvasSource, /requirement-map-comment-badge \{ position: absolute;[\s\S]*top: -9px; left: -9px/);
  assert.match(stylesSource, /--pd-comment-accent-color: #F5B100/);
  assert.match(stylesSource, /--pd-comment-accent-surface-color: #FFF6D6/);
  assert.doesNotMatch(stylesSource, /--pd-comment-accent-border-color/);
  assert.match(statsSource, /\.requirement-map-comment-total \{ color: var\(--pd-comment-accent-color\); \}/);
  assert.match(canvasSource, /\.requirement-map-comment-badge \{[^}]*border: 1px solid transparent;[^}]*background: var\(--pd-comment-accent-surface-color\);/);
  assert.match(canvasSource, /color: var\(--pd-comment-accent-color\)/);
  assert.match(canvasSource, /\.requirement-map-comment-badge:hover,[^}]*border-color: transparent;[^}]*background: var\(--pd-comment-accent-surface-color\)/);
});

test("zero, loading and comment error states keep their distinct colors", () => {
  assert.match(statsSource, /\.requirement-map-stats-count \{ color: #c7255d/);
  assert.match(statsSource, /\.requirement-map-proposal-total \{ color: #15803d; \}/);
  assert.match(statsSource, /'is-zero': Number\(proposalCount\) === 0/);
  assert.match(statsSource, /\.requirement-map-stats-count\.is-zero,[\s\S]*\.requirement-map-stats-count\.is-loading \{ color: #202938/);
  assert.match(statsSource, /\.requirement-map-stats \.requirement-map-stats-count\.is-error \{ color: #c7255d/);
  assert.match(canvasSource, /\.requirement-map-comment-badge\.is-error \{ border-color: #a22937; background: #a22937; color: #fff; \}/);
  assert.match(canvasSource, /\.requirement-map-comment-badge\.is-error:hover,[^}]*background: #8f2431;[^}]*color: #fff;[^}]*outline-color: rgb\(162 41 55 \/ 22%\)/);
});

test("directory nodes show subtree comment totals without changing root or product card counts", () => {
  const rootTemplate = canvasSource.match(
    /<template #node-catalog-root="\{ data \}">[\s\S]*?<\/template>/,
  )?.[0] || "";
  const directoryTemplate = canvasSource.match(
    /<template #node-catalog-directory="\{ data \}">[\s\S]*?<\/template>/,
  )?.[0] || "";
  const productTemplate = canvasSource.match(
    /<template #node-catalog-product="\{ data \}">[\s\S]*?<\/template>/,
  )?.[0] || "";

  assert.match(canvasSource, /props\.sourceTree \|\| buildRequirementMindMapSourceTree\(props\.tree, \{[\s\S]*readOnlySoftwareRequirements: props\.readOnlySoftwareRequirements/);
  assert.match(canvasSource, /function catalogCommentCount\(data\)[\s\S]*productCommentTotalForTree\(data, commentCounts\.matchedCounts\.value\)/);
  assert.equal(canvasSource.match(/<RequirementMindMapStats/g)?.length, 2);
  assert.match(rootTemplate, /class="requirement-map-root-product-count">\{\{ data\.productCount \}\} 个产品/);
  assert.doesNotMatch(rootTemplate, /RequirementMindMapStats|data\.requirementCount|catalogCommentCount/);
  assert.equal(directoryTemplate.match(/<RequirementMindMapStats/g)?.length, 2);
  assert.equal(directoryTemplate.match(/:proposal-count="data\.proposalCount"/g)?.length, 2);
  assert.equal(directoryTemplate.match(/class="requirement-map-directory-product-count">\{\{ data\.productCount \}\} 个产品/g)?.length, 2);
  assert.equal(directoryTemplate.match(/:comment-count="catalogCommentCount\(data\)"/g)?.length, 2);
  assert.match(directoryTemplate, /:comment-loading="commentCountsLoading"[\s\S]*:comment-error="commentCountsError"/);
  assert.doesNotMatch(productTemplate, /requirement-map-comment-total/);
  assert.doesNotMatch(productTemplate, /RequirementMindMapStats/);
  assert.match(productTemplate, /class="requirement-map-comment-badge/);
});

test("shared catalog statistics remain accessible and remeasure each node independently", () => {
  assert.match(statsSource, /displayedRequirementCount = computed\(\(\) => displayedHardwareRequirementCount\([\s\S]*requirementCount[\s\S]*softwareRequirementCount/);
  assert.match(statsSource, /\{\{ proposalCount \}\}[\s\S]*条提议[\s\S]*\{\{ displayedRequirementCount \}\}[\s\S]*条\{\{ requirementLabel \}\}[\s\S]*\{\{ commentCount \}\}[\s\S]*条留言/);
  assert.doesNotMatch(statsSource, /条软件需求|requirement-map-software-total/);
  assert.doesNotMatch(statsSource, /productCount/);
  assert.match(canvasSource, /function directoryContentSummary\(data\)[\s\S]*showProposals\.value \? `\$\{data\.proposalCount \|\| 0\} 条提议`[\s\S]*showRequirements\.value \? `\$\{displayedHardwareRequirementCount\(data\.requirementCount, data\.softwareRequirementCount\)\} 条\$\{data\.requirementLabel \|\| "硬件需求"\}`/);
  assert.match(statsSource, /role="status"[\s\S]*:aria-label="accessibleLabel"/);
  assert.match(statsSource, /element\.value\.scrollWidth,[\s\S]*element\.value\.clientWidth/);
  assert.match(statsSource, /new ResizeObserver/);
  assert.match(statsSource, /--requirement-map-stats-font-size/);
  assert.match(statsSource, /\.requirement-map-stats \{[^}]*white-space: nowrap/);
  assert.match(statsSource, /\.requirement-map-stats-count\.is-zero/);
  assert.match(statsSource, /commentLoading[\s\S]*commentError/);
});

test("popover renders the multi-acceptor comment lifecycle", () => {
  assert.match(popoverSource, /role="dialog"/);
  assert.match(popoverSource, /aria-modal="false"/);
  assert.doesNotMatch(popoverSource, /modal-layer|overlay|backdrop/);
  assert.match(popoverSource, /加载更早留言/);
  assert.match(popoverSource, /等待他人受理/);
  assert.match(popoverSource, /受理留言/);
  assert.match(popoverSource, /comment\.acceptors\.length[\s\S]*人已受理/);
  assert.match(popoverSource, /<ul :aria-label="`\$\{comment\.authorName\}的留言受理人列表`">/);
  assert.match(popoverSource, /v-for="\(acceptor, index\) in comment\.acceptors"/);
  assert.match(popoverSource, /acceptor\.name[\s\S]*formatTime\(acceptor\.acceptedAt\)/);
  assert.match(popoverSource, /你已受理/);
  assert.match(popoverSource, /v-else-if="comment\.canAccept"/);
  assert.match(popoverSource, /确认完成并删除/);
  assert.match(popoverSource, /acceptProductComment/);
  assert.match(popoverSource, /completeProductComment/);
  assert.match(popoverSource, /PRODUCT_COMMENT_ALREADY_ACCEPTED/);
  assert.match(popoverSource, /该留言已由其他人受理/);
  assert.match(popoverSource, /refreshed \? "，已刷新最新状态。"/);
  assert.match(popoverSource, /workflowError\.action === 'accept'/);
  assert.match(popoverSource, /workflowError\.action === 'complete'/);
  assert.match(popoverSource, /<template v-if="projectWorkflow">[\s\S]*comment\.canAcknowledge[\s\S]*<template v-else>/);
  assert.doesNotMatch(popoverSource, /unconfirmed|确认已查看|已确认全部留言/);
  assert.match(popoverSource, /maxlength="2000"/);
  assert.match(popoverSource, /const drafts = createProductCommentDraftStore\(\)/);

  assert.match(popoverSource, /event\.key !== "Escape"/);
  assert.match(popoverSource, /draftIdentity: \{ type: String, default: "" \}/);
  assert.match(popoverSource, /white-space: pre-wrap/);
  assert.match(popoverSource, /width: min\(412px, calc\(100vw - 16px\)\)/);
});

test("comment panel favors the right of the product card and remains inside the viewport", () => {
  assert.deepEqual(positionProductCommentBeside({ left: 100, right: 280, top: 20 }, 412, 574, 1200, 800), { left: 287, top: 20 });
  assert.deepEqual(positionProductCommentBeside({ left: 850, right: 1030, top: 720 }, 412, 574, 1200, 800), { left: 431, top: 218 });
  assert.deepEqual(positionProductCommentBeside({ left: 350, right: 530, top: 120 }, 412, 574, 900, 800), { left: 480, top: 120 });
  assert.deepEqual(clampProductCommentPosition(-100, -20, 412, 300, 1200, 800), { left: 8, top: 8 });
  assert.deepEqual(clampProductCommentPosition(1100, 700, 412, 574, 1200, 800), { left: 780, top: 218 });
  assert.deepEqual(clampProductCommentPosition(700, 100, 412, 574, 900, 600), { left: 480, top: 18 });
});

test("desktop comment panel has about 80% of its previous area and its header moves by pointer or keyboard", () => {
  assert.match(popoverSource, /const POPOVER_MAX_HEIGHT = 574/);
  assert.match(popoverSource, /maxHeight: `\$\{position\.maxHeight\}px`/);
  assert.match(popoverSource, /\.product-comment-body \{[^}]*flex: 1 1 auto;[^}]*overflow-y: auto/);
  assert.match(popoverSource, /\.product-comment-popover \{[\s\S]*?width: min\(412px, calc\(100vw - 16px\)\);[\s\S]*?height: min\(574px, calc\(100vh - 16px\)\);[\s\S]*?max-height: min\(574px/);
  assert.ok(Math.abs((412 * 574) / (460 * 643) - 0.8) < 0.001);
  assert.match(popoverSource, /cardElement: \{ type: Object, default: null \}/);
  assert.match(popoverSource, /props\.cardElement\?\.isConnected \? props\.cardElement : anchor/);
  assert.match(canvasSource, /function productCommentCard\(nodeId\)[\s\S]*?\.requirement-map-product\[data-requirement-map-node-id\]/);
  assert.match(canvasSource, /card: productCommentCard\(data\.id\)/);
  assert.match(canvasSource, /:card-element="commentPopover\.card"/);
  assert.match(popoverSource, /class="product-comment-head"[\s\S]*?:role="'group'"[\s\S]*?tabindex="0"[\s\S]*?:aria-label="`移动\$\{title\}框/);
  assert.match(popoverSource, /@pointerdown="startDrag"[\s\S]*?@keydown="moveWithKeyboard"/);
  assert.match(popoverSource, /data-product-comment-close[^>]*@pointerdown\.stop/);
  assert.doesNotMatch(popoverSource, /product-comment-drag|GripVertical/);
  assert.match(popoverSource, /setPointerCapture\(event\.pointerId\)/);
  assert.match(popoverSource, /event\.target !== event\.currentTarget/);
  assert.match(popoverSource, /function moveWithKeyboard\(event\)[\s\S]*?ArrowLeft[\s\S]*?ArrowRight[\s\S]*?ArrowUp[\s\S]*?ArrowDown/);
  assert.match(popoverSource, /desktopPlacement\?\.key === targetKey\.value && desktopPlacement\.moved/);
  assert.match(popoverSource, /positionProductCommentBeside\(/);
  assert.match(popoverSource, /positionSequence \+= 1;[\s\S]*?desktopPlacement = null/);
  assert.match(popoverSource, /function handleWindowResize\(\)[\s\S]*?positionPopover\(\)/);
});

test("desktop composer grows with its draft at every width", () => {
  assert.match(popoverSource, /class="product-comment-compose-field"[\s\S]*?<textarea[\s\S]*?ref="desktopTextareaRef"[\s\S]*?rows="1"[\s\S]*?maxlength="2000"/);
  assert.equal((popoverSource.match(/aria-label="留言内容"/g) || []).length, 1);
  assert.doesNotMatch(popoverSource, /<label :for="`\$\{titleId\}-input`">新增留言<\/label>/);
  assert.match(popoverSource, /\.product-comment-composer \{[^}]*flex-direction: column; padding: 9px 12px 10px; \}/);
  assert.doesNotMatch(popoverSource, /\.product-comment-composer \{[^}]*border-top:|\.product-comment-composer \{[^}]*background:/);
  assert.match(popoverSource, /class="product-comment-compose-field"[\s\S]*?:aria-label="submitting \? '发送中' : '发送留言'"[\s\S]*?:aria-busy="submitting"/);

  assert.doesNotMatch(popoverSource, /normalizeDesktopDraft|draft\.value\.replace\(\/\[\\r\\n\]/);
  assert.match(popoverSource, /watch\(draft, resizeDesktopComposer, \{ flush: "post" \}\)/);
  assert.match(popoverSource, /function resizeDesktopComposer\(\)[\s\S]*?field\.scrollHeight[\s\S]*?DESKTOP_COMPOSER_MAX_HEIGHT/);
  assert.match(popoverSource, /function handleDesktopComposerKeydown\(event\)[\s\S]*?event\.shiftKey[\s\S]*?event\.isComposing[\s\S]*?event\.preventDefault\(\);[\s\S]*?submitComment\(\)/);
  assert.match(popoverSource, /\.product-comment-compose-field \{ position: relative; min-height: 40px; \}/);
  assert.match(popoverSource, /\.product-comment-composer \.product-comment-compose-field textarea \{[^}]*height: 40px; min-height: 40px; max-height: 106px;[^}]*padding: 10px 46px 4px 12px; resize: none;/);
  assert.match(popoverSource, /\.product-comment-composer \.product-comment-compose-field button\[type="submit"\] \{[^}]*width: 32px; height: 32px;[^}]*border-radius: 50%;/);
  assert.match(popoverSource, /\.product-comment-composer \.product-comment-compose-field button\[type="submit"\] \{[^}]*bottom: 4px;/);

  assert.match(popoverSource, /const drafts = createProductCommentDraftStore\(\)/);
  assert.match(popoverSource, /draft\.value = "";[\s\S]*?saveDraft\(\)/);
});

test("canvas gestures and outside clicks keep comments open; only lost products or navigation close them", () => {
  for (const name of ["handleViewportChange", "zoomCanvas", "panCanvas", "handleGlobalCtrlWheel"]) {
    const body = canvasSource.match(new RegExp(`(?:async )?function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n\\}`))?.[0] || "";
    assert.doesNotMatch(body, /closeCommentsForMobileViewport\(\)/);
    assert.doesNotMatch(body, /closeProductComments\(/);
  }
  assert.doesNotMatch(canvasSource, /function closeCommentsForMobileViewport/);
  assert.match(popoverSource, /function handleDocumentPointerdown\(event\)[\s\S]*?if \(deleteMenu\.value\) closeDeleteMenu\(\)/);
  assert.doesNotMatch(popoverSource, /function handleDocumentPointerup|OUTSIDE_CLICK_DISTANCE/);
  assert.match(popoverSource, /event\.key !== "Escape" \|\| !deleteMenu\.value/);
  assert.match(popoverSource, /function handleDocumentKeydown\(event\)[\s\S]*?props\.guarded[\s\S]*?requestClose\(\)/);
  assert.match(popoverSource, /data-product-comment-close[^>]*@click="requestClose"/);
  assert.match(canvasSource, /watch\(visibleProductNodeIds,[\s\S]*?ids\.includes\(commentPopover\.value\.target\?\.nodeId\)[\s\S]*?closeProductComments\(/);
  assert.match(canvasSource, /watch\(\(\) => props\.active,[\s\S]*?closeProductComments\(/);
  assert.match(canvasSource, /:draft-identity="draftIdentity"/);
  assert.match(popoverSource, /submitSequence[\s\S]*?sequence !== submitSequence \|\| !props\.open \|\| targetKey\.value !== activeTargetKey/);
});

test("acceptor rows remain readable without nested cards", () => {
  assert.match(popoverSource, /\.product-comment-accepted ul \{[\s\S]*list-style: none/);
  assert.match(popoverSource, /\.product-comment-accepted li \{[\s\S]*justify-content: space-between/);
  assert.match(popoverSource, /\.product-comment-accepted strong \{[\s\S]*overflow-wrap: anywhere/);
  assert.doesNotMatch(popoverSource, /product-comment-acceptor-card/);
});

test("revision refreshes an open popover even when the total count is unchanged", () => {
  assert.match(popoverSource, /commentRevision: \{ type: String/);
  assert.match(popoverSource, /watch\(\[\(\) => props\.commentCount, \(\) => props\.commentRevision\]/);
  assert.match(popoverSource, /String\(revision \|\| ""\) === knownServerRevision\.value/);
  assert.match(popoverSource, /loadComments\(\{[\s\S]*preserve: true/);
  assert.match(popoverSource, /emit\("state-change", \{[\s\S]*revision: knownServerRevision\.value/);
});

test("comments render as aligned light-blue chat bubbles with directional tails", () => {
  assert.match(popoverSource, /class="product-comment-item"[\s\S]*'is-own': comment\.isOwn/);
  assert.match(popoverSource, /class="product-comment-bubble"/);
  assert.match(popoverSource, /--comment-bubble-background: #eaf4ff/);
  assert.match(popoverSource, /--comment-bubble-border: #b8cee6/);
  assert.match(popoverSource, /\.product-comment-item \{[\s\S]*justify-content: flex-start/);
  assert.match(popoverSource, /\.product-comment-item\.is-own \{ justify-content: flex-end/);
  assert.match(popoverSource, /\.product-comment-bubble::after[\s\S]*bottom: -5px/);
  assert.match(popoverSource, /:not\(\.is-own\)[\s\S]*::after \{ left: 13px/);
  assert.match(popoverSource, /\.is-own[\s\S]*::after \{ right: 13px/);
  assert.match(popoverSource, /overflow-wrap: anywhere; white-space: pre-wrap/);
});

test("message scrolling stays separate from the desktop composer", () => {

  assert.match(popoverSource, /ref="messageScrollerRef" class="product-comment-body"/);
  assert.match(popoverSource, /\.product-comment-body \{[^}]*flex: 1 1 auto;[^}]*overflow-y: auto/);
  assert.match(popoverSource, /\.product-comment-composer \{[\s\S]*flex: 0 0 auto/);
  assert.match(popoverSource, /scrollToLatestMessage/);
  assert.match(popoverSource, /restoreScrollAfterPrepend/);
  assert.match(popoverSource, /isNearLatestMessage/);
});

test("deletion opens the same desktop confirmation modal at every width", () => {
  assert.match(popoverSource, /@contextmenu="openDeleteMenu\(comment, \$event\)"/);
  assert.match(popoverSource, /event\.key === "ContextMenu"/);
  assert.match(popoverSource, /event\.key === "F10" && event\.shiftKey/);
  assert.match(popoverSource, /role="menu"[\s\S]*role="menuitem"[\s\S]*删除留言/);
  assert.doesNotMatch(popoverSource, /class="product-comment-delete"/);

  assert.match(popoverSource, /<UnsavedChangesDialog[\s\S]*:open="open && deleteConfirmId !== null"[\s\S]*title="删除留言"[\s\S]*confirm-text="确认删除"[\s\S]*:busy="deletingId !== null"[\s\S]*:z-index="2700"[\s\S]*@cancel="cancelDelete"[\s\S]*@confirm="confirmDeleteFromDialog"/);
  assert.match(popoverSource, /:error-message="deleteError\?\.id === deleteConfirmId \? deleteError\.message : ''"/);
  assert.match(popoverSource, /fallback-focus-selector="\[data-product-comment-close\]"/);
  assert.match(popoverSource, /if \(deleteConfirmId\.value !== null\) return;/);
  assert.match(popoverSource, /if \(sequence !== deleteSequence \|\| !props\.open \|\| targetKey\.value !== activeTargetKey\) return;/);
  assert.match(popoverSource, /if \(sequence === deleteSequence\) deletingId\.value = null/);
  assert.match(popoverSource, /v-if="comment\.canComplete"[\s\S]*@click="completeComment\(comment\)"/);
  assert.match(popoverSource, /if \(deleteMenu\.value\)[\s\S]*restoreFocus: true/);
});
