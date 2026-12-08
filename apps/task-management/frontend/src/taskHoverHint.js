import "./taskHoverHint.css";
import { showTaskTooltip } from "./taskTooltipLayer.js";

// One delegated listener set for all cards, including large mind maps.
const attribute = "data-task-hover-hint";
let users = 0, anchor = null, described = null, hint = null, pointerFocus = false;
let sequence = 0;
const gap = 6, margin = 8;

function hide() {
  if (described && hint) {
    const ids = (described.getAttribute("aria-describedby") || "").split(/\s+/).filter(id => id && id !== hint.id);
    if (ids.length) described.setAttribute("aria-describedby", ids.join(" "));
    else described.removeAttribute("aria-describedby");
  }
  hint?.remove();
  hint = anchor = described = null;
}

function show(element, target = element) {
  hide();
  const text = element?.getAttribute(attribute);
  if (!text || !element.isConnected || !element.getClientRects().length) return;
  anchor = element;
  described = target;
  hint = document.createElement("div");
  hint.id = `task-hover-hint-${++sequence}`;
  hint.className = "task-hover-hint";
  hint.setAttribute("role", "tooltip");
  hint.textContent = text;
  // Mount inside an open native dialog so its inert boundary is respected.
  (element.closest("dialog[open]") || document.body).append(hint);
  showTaskTooltip(hint);
  const bounds = element.getBoundingClientRect(), box = hint.getBoundingClientRect();
  hint.style.left = `${Math.max(margin, Math.min(bounds.left, innerWidth - box.width - margin))}px`;
  hint.style.top = `${Math.max(margin, bounds.bottom + gap + box.height <= innerHeight - margin
    ? bounds.bottom + gap : bounds.top - gap - box.height)}px`;
  const ids = (target.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean);
  target.setAttribute("aria-describedby", [...ids, hint.id].join(" "));
}

const targetOf = event => event.target?.closest?.(`[${attribute}]`);
function enter(event) {
  if (event.pointerType === "touch" || event.buttons) return;
  const element = targetOf(event);
  if (element && !element.contains(event.relatedTarget)) show(element);
}
function leave(event) {
  if (anchor && !anchor.contains(event.relatedTarget)) hide();
}
function focus(event) {
  if (!pointerFocus) show(targetOf(event), event.target);
}
function blur(event) {
  if (anchor?.contains(event.target) && !anchor.contains(event.relatedTarget)) hide();
}
function pointerdown() { pointerFocus = true; hide(); }
function keydown(event) {
  pointerFocus = false;
  const dismissEscape = event.key === "Escape" && hint;
  hide();
  if (dismissEscape) {
    event.preventDefault();
    event.stopPropagation();
  }
}
const events = { pointerover: enter, pointerout: leave, focusin: focus, focusout: blur, pointerdown, keydown, scroll: hide, wheel: hide };
function listen(add) {
  const method = add ? "addEventListener" : "removeEventListener";
  for (const [name, handler] of Object.entries(events)) document[method](name, handler, true);
  window[method]("resize", hide);
  window[method]("blur", hide);
}
function update(element, binding) {
  const value = String(binding.value || "");
  if (value) element.setAttribute(attribute, value);
  else element.removeAttribute(attribute);
  if (anchor === element && binding.value !== binding.oldValue) show(element, described || element);
}

export const taskHoverHint = {
  mounted(element, binding) {
    update(element, binding);
    if (users++ === 0) listen(true);
  },
  updated: update,
  beforeUnmount(element) {
    if (anchor === element) hide();
    element.removeAttribute(attribute);
    if (--users === 0) { hide(); listen(false); pointerFocus = false; }
  },
};
