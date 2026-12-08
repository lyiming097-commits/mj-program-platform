import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

import {
  extractProjectOutputLinks,
  projectOutputLinkLabel,
  projectOutputLinkNavigation,
  validProjectOutputLink,
} from "./project-output-links.js";

const component = readFileSync(new URL("./ProjectOutputLinks.vue", import.meta.url), "utf8");
const projectsBoard = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");
const navigationSource = readFileSync(new URL("./project-output-links.js", import.meta.url), "utf8");
const nginx = readFileSync(new URL("../../../nginx.conf", import.meta.url), "utf8");
const bridgeHtml = readFileSync(new URL("../../../public/open-alidoc.html", import.meta.url), "utf8");
const bridgeScript = readFileSync(new URL("../../../public/open-alidoc.js", import.meta.url), "utf8");
const origin = "https://oa.hzmaijie.com";

test("project output links are extracted from plain and embedded HTTP content", () => {
  assert.deepEqual(extractProjectOutputLinks("https://example.com/document"), [
    "https://example.com/document",
  ]);
  assert.deepEqual(extractProjectOutputLinks(
    "主文档：https://example.com/main，备用文档 (https://docs.example.com/backup).\n再次引用 https://example.com/main",
  ), [
    "https://example.com/main",
    "https://docs.example.com/backup",
  ]);
});

test("project output links ignore unsupported protocols and malformed text", () => {
  assert.deepEqual(extractProjectOutputLinks(
    "www.example.com ftp://example.com/file javascript:example.org https:// user@example.net",
  ), []);
  assert.deepEqual(extractProjectOutputLinks("https://user:pass@example.com/spec https://example.com/ok"), ["https://example.com/ok"]);
});

test("project output link extraction does not infer bare domains", () => {
  assert.deepEqual(extractProjectOutputLinks(
    "example.com www.example.cn/path 111111google.com https://docs.example.com/spec",
  ), ["https://docs.example.com/spec"]);
});

test("saved output links use their name or fall back to the URL hostname", () => {
  assert.equal(projectOutputLinkLabel({ name: "设计说明", url: "https://docs.example.com/spec" }), "设计说明");
  assert.equal(projectOutputLinkLabel({ name: "", url: "https://docs.example.com/spec" }), "docs.example.com");
  assert.equal(validProjectOutputLink("https://docs.example.com/spec"), true);
  assert.equal(validProjectOutputLink("http://example.com"), true);
  assert.equal(validProjectOutputLink("ftp://example.com/file"), false);
  assert.equal(validProjectOutputLink("javascript:alert(1)"), false);
  assert.equal(validProjectOutputLink("https://user:pass@example.com/spec"), false);
  assert.equal(validProjectOutputLink("http://user@example.com/spec"), false);
});

test("desktop DingTalk SDK and cold-start UA open HTTP(S) in the workbench", () => {
  const original = "https://docs.example.com/spec?name=%E8%AF%B4%E6%98%8E&part=2";
  for (const environment of [
    { platform: "PC" },
    { userAgent: "Mozilla/5.0 (Windows NT 10.0) DingTalk" },
    { userAgent: "Mozilla/5.0 (Macintosh) DingTalk" },
    { userAgent: "dingtalk-win/7.0 webDt/PC" },
    { userAgent: "Mozilla/5.0 DingTalk webDt/PC" },
  ]) {
    const navigation = projectOutputLinkNavigation(original, { origin, ...environment });
    const appLink = new URL(navigation.href);
    assert.equal(`${appLink.origin}${appLink.pathname}`, "https://applink.dingtalk.com/page/link");
    assert.equal(appLink.searchParams.get("url"), original);
    assert.equal(appLink.searchParams.get("targetDesktop"), "workbench");
    assert.equal(navigation.mode, "dingtalk");
    assert.equal(navigation.target, undefined);
    assert.equal(navigation.rel, undefined);
  }
  const http = "http://docs.example.com/spec?a=1&b=2";
  assert.equal(new URL(projectOutputLinkNavigation(http, { platform: "pc", origin }).href).searchParams.get("url"), http);
  assert.doesNotMatch(navigationSource, /window\.open|location\.assign|preventDefault|biz\.util\.openLink/);
});

test("portal DingTalk marker opens workbench from top frame even without desktop SDK", () => {
  const original = "https://example.com/doc";
  const navigation = projectOutputLinkNavigation(original, {
    origin, platform: "notInDingTalk", portalEmbedded: true, portalDingTalk: true,
  });
  assert.equal(new URL(navigation.href).searchParams.get("url"), original);
  assert.equal(navigation.target, "_top");
  assert.equal(navigation.rel, undefined);
});

test("mobile DingTalk and ordinary browsers retain native new-page navigation", () => {
  const original = "http://docs.example.com/spec?x=1&y=2";
  const native = { href: original, target: "_blank", rel: "noopener noreferrer", mode: "new-page" };
  assert.deepEqual(projectOutputLinkNavigation(original), native);
  assert.deepEqual(projectOutputLinkNavigation(original, { platform: "notInDingTalk", userAgent: "DingTalk Windows" }), native);
  assert.deepEqual(projectOutputLinkNavigation(original, { platform: "ios", portalEmbedded: true, portalDingTalk: true }), native);
  assert.deepEqual(projectOutputLinkNavigation(original, { userAgent: "DingTalk iPhone" }), native);
  assert.deepEqual(projectOutputLinkNavigation(original, { platform: "pc", userAgent: "DingTalk Android" }), native);
  assert.deepEqual(projectOutputLinkNavigation(original, { portalEmbedded: true }), native);
});

test("malformed and unsupported saved URLs cannot navigate", () => {
  for (const value of ["", "javascript:alert(1)", "data:text/html,test", "ftp://example.com/file", "//example.com/file", "/relative/file", "https://", "https://exa mple.com", "https://user:pass@example.com/doc", "http://user@example.com/doc"]) {
    assert.equal(validProjectOutputLink(value), false);
    assert.equal(projectOutputLinkNavigation(value, { platform: "pc" }), null);
    assert.equal(projectOutputLinkNavigation(value), null);
  }
});

test("AliDocs on desktop DingTalk uses this app's validated bridge page", () => {
  const original = "https://alidocs.dingtalk.com/uni-preview?extension=html&bizType=text&fileId=236498543875#section";
  const navigation = projectOutputLinkNavigation(original, { origin, platform: "PC", portalEmbedded: true });
  const appLink = new URL(navigation.href);
  const bridge = new URL(appLink.searchParams.get("url"));
  assert.equal(`${bridge.origin}${bridge.pathname}`, `${origin}/dev-management/open-alidoc.html`);
  assert.equal(decodeURIComponent(bridge.hash.slice(1)), original);
  assert.equal(navigation.target, "_top");
  assert.deepEqual(projectOutputLinkNavigation(original, { origin }), {
    href: original, target: "_blank", rel: "noopener noreferrer", mode: "new-page",
  });
  assert.equal(new URL(projectOutputLinkNavigation(original, { platform: "pc" }).href).searchParams.get("url"), original);
  assert.equal(new URL(projectOutputLinkNavigation("http://alidocs.dingtalk.com/doc", { origin, platform: "pc" }).href).searchParams.get("url"), "http://alidocs.dingtalk.com/doc");
});

test("AliDocs bridge redirects only exact HTTPS host and exposes a timeout retry", () => {
  assert.match(bridgeHtml, /<script defer src="\/dev-management\/open-alidoc\.js"><\/script>/);
  assert.match(bridgeHtml, /id="status" role="status"/);
  assert.match(bridgeHtml, /id="retry" hidden/);
  const run = (hash) => {
    const redirects = [];
    const status = { textContent: "" };
    const retry = { hidden: true, href: "" };
    const timers = [];
    runInNewContext(bridgeScript, {
      URL, decodeURIComponent,
      location: { hash, replace: (url) => redirects.push(url) },
      document: { getElementById: (id) => id === "status" ? status : retry },
      setTimeout: (callback, ms) => timers.push({ callback, ms }),
    });
    return { redirects, status, retry, timers };
  };
  const doc = "https://alidocs.dingtalk.com/i/nodes/manual?x=1&y=2";
  const valid = run(`#${encodeURIComponent(doc)}`);
  assert.deepEqual(valid.redirects, [doc]);
  assert.equal(valid.retry.href, doc);
  assert.equal(valid.retry.hidden, true);
  assert.equal(valid.timers[0].ms, 8000);
  valid.timers[0].callback();
  assert.match(valid.status.textContent, /未能自动打开/);
  assert.equal(valid.retry.hidden, false);
  for (const invalid of ["", "https://evil.example/doc", "https://alidocs.dingtalk.com.evil.example/doc", "http://alidocs.dingtalk.com/doc", "https://user@alidocs.dingtalk.com/doc", "javascript:alert(1)", "%bad"]) {
    const result = run(`#${encodeURIComponent(invalid)}`);
    assert.deepEqual(result.redirects, []);
    assert.match(result.status.textContent, /链接无效/);
    assert.equal(result.retry.hidden, true);
  }
});

test("bridge resources have exact non-SPA Nginx routes", () => {
  assert.match(nginx, /location = \/dev-management\/open-alidoc\.html \{\s*try_files \/open-alidoc\.html =404;\s*add_header Cache-Control "no-store, no-cache, must-revalidate" always;/);
  assert.match(nginx, /location = \/dev-management\/open-alidoc\.js \{\s*try_files \/open-alidoc\.js =404;\s*add_header Cache-Control "no-store, no-cache, must-revalidate" always;/);
});

test("project output links keep native anchors with environment-specific names", () => {
  assert.match(component, /v-if="links\.length"/);
  assert.match(component, /v-for="\{ link, navigation \} in navigationRows"/);
  assert.match(component, /projectOutputLinkNavigation\(link\.url, \{/);
  assert.match(component, /window\.location\.origin/);
  assert.match(component, /navigator\.userAgent/);
  assert.match(component, /window\.dd\?\.env\?\.platform \|\| window\.DingTalkPC\?\.env\?\.platform/);
  assert.match(component, /window\.frameElement\?\.dataset\.portalEmbed === "true"/);
  assert.match(component, /window\.frameElement\?\.dataset\.portalDingtalk === "true"/);
  assert.match(component, /v-if="navigation"/);
  assert.match(component, /:href="navigation\.href"/);
  assert.match(component, /:target="navigation\.target"/);
  assert.match(component, /:rel="navigation\.rel"/);
  assert.match(component, /:title="link\.url"/);
  assert.match(component, /:aria-label="accessibleLabel\(link, navigation\)"/);
  assert.match(component, /在新页面打开/);
  assert.match(component, /在钉钉工作台打开/);
  assert.match(component, /v-else class="project-output-link-unavailable"/);
  assert.match(component, /链接不可用/);
  assert.match(component, /projectOutputLinkLabel\(link\)/);
  assert.match(component, /编辑成果链接/);
  assert.match(component, /删除成果链接/);
  assert.match(component, /<ExternalLink[^>]*aria-hidden="true"/);
  assert.doesNotMatch(component, /preventDefault|openingLink|handleLinkClick|onMounted|apiGet|loadLoginSession|useDevManagementNotifications|window\.open|location\.assign|biz\.util\.openLink/);
});

test("both output views separate description, links and attachments", () => {
  assert.match(projectsBoard, /import ProjectOutputLinks/);
  assert.equal((projectsBoard.match(/aria-label="成果说明"/g) || []).length, 2);
  assert.equal((projectsBoard.match(/aria-label="成果链接"/g) || []).length, 2);
  assert.equal((projectsBoard.match(/aria-label="成果附件"/g) || []).length, 2);
  assert.equal((projectsBoard.match(/class="pd-output-section"/g) || []).length, 6);
  assert.equal((projectsBoard.match(/aria-label="成果内容"/g) || []).length, 0);
  assert.match(projectsBoard, /\.pd-output-section \{[^}]*border: 1px solid #e1e8f0;[^}]*border-radius: 7px;[^}]*background: #fbfdff;/);
  assert.doesNotMatch(projectsBoard, /\.pd-output-section \{[^}]*border-top:/);
  assert.equal((projectsBoard.match(/<ProjectOutputLinks/g) || []).length, 2);
  assert.doesNotMatch(projectsBoard, /pd-output-content-(?:section|actions|label|hint|group)/);
  assert.doesNotMatch(projectsBoard, /:result-text="output\.resultText"/);
  assert.match(projectsBoard, /class="pd-output-header"[\s\S]*v-if="output\.id && !projectLocked"[\s\S]*>上传链接<\/button>/);

  assert.match(projectsBoard, /output\.links\?\.length/);
  assert.match(projectsBoard, /output\.attachments\?\.length/);
});

test("output descriptions save as plain text without automatic classification", () => {
  const saveFunction = projectsBoard.match(/async function saveOutputResult[\s\S]*?\n}\n\nasync function submitOutput/)?.[0] || "";
  assert.match(saveFunction, /resultText: value/);
  assert.match(saveFunction, /updateStageOutput/);
  assert.match(saveFunction, /createStageOutput/);
  assert.doesNotMatch(saveFunction, /resolveProjectOutputContent|createStageOutputLink|failedLinks/);
  assert.match(projectsBoard, /@change="saveOutputResult\(output, \$event\)"/);
  assert.doesNotMatch(projectsBoard, /@paste="pasteOutputContent/);
});

test("output link dialog supports create and edit with draft protection", () => {
  assert.match(projectsBoard, /createStageOutputLink/);
  assert.match(projectsBoard, /updateStageOutputLink/);
  assert.match(projectsBoard, /deleteStageOutputLink/);
  assert.match(projectsBoard, /outputLinkDraftDirty/);
  assert.match(projectsBoard, /draftExitTarget\.value === "outputLink"/);
  assert.match(projectsBoard, /ref="outputLinkUrlInput"/);
  assert.match(projectsBoard, /type="url"[^>]*maxlength="2048"[^>]*required/);
  assert.match(projectsBoard, /maxlength="255"/);
  assert.match(projectsBoard, /validProjectOutputLink\(outputLinkDraft\.url\)/);
  assert.match(projectsBoard, /notify\(toErrorMessage\(error, "成果链接保存失败"\)\)/);
  assert.match(projectsBoard, /restoreProjectDialogFocus\(trigger\)/);
});

test("output completion state accepts links or attachments but not an unsubmitted description", () => {
  assert.match(projectsBoard, /output\?\.submittedAt \|\| output\?\.links\?\.length \|\| output\?\.attachments\?\.length/);
  assert.match(projectsBoard, /output\.isRequired !== false && !output\.links\?\.length && !output\.attachments\?\.length && !output\.submittedAt/);
  assert.match(projectsBoard, /return counts\.length \? counts\.join\(" · "\) : "待补充成果"/);
});
