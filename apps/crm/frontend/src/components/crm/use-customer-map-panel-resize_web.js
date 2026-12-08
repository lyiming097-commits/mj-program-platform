import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';

const railWidth = 32;
const categoryMinimum = 220;
const nationalMinimum = 220;
const provinceMinimum = 348;

function clamp(value, { min, max }) {
  return Math.round(Math.max(min, Math.min(max, value)));
}

export function useCustomerMapPanelResize({ province, categoryCollapsed, listCollapsed, nationalCollapsed, disabled, onResize }) {
  const workspaceRef = ref(null);
  const workspaceWidth = ref(1200);
  const viewportWidth = ref(window.innerWidth);
  const preferredCategory = ref(null);
  const preferredNational = ref(null);
  const preferredProvince = ref(null);
  const resizing = ref('');
  const compact = computed(() => viewportWidth.value <= 1100);
  const unavailable = computed(() => compact.value || disabled.value);
  const listPreference = () => province.value ? preferredProvince : preferredNational;
  const defaultCategory = computed(() => Math.min(300, Math.max(200, viewportWidth.value * 0.18)));

  function layout(isProvince, isListCollapsed) {
    const listMinimum = isProvince ? provinceMinimum : nationalMinimum;
    const mapMinimum = Math.max(240, Math.min(360, workspaceWidth.value - categoryMinimum - listMinimum));
    const available = workspaceWidth.value - mapMinimum;
    const listFloor = isListCollapsed ? railWidth : listMinimum;
    const category = compact.value ? Math.round(defaultCategory.value) : clamp(preferredCategory.value ?? defaultCategory.value, {
      min: categoryMinimum, max: Math.max(categoryMinimum, available - listFloor),
    });
    const categorySpace = categoryCollapsed.value ? railWidth : category;
    const listBounds = { min: listMinimum, max: Math.max(listMinimum, available - categorySpace) };
    const preferredList = isProvince ? preferredProvince.value : preferredNational.value;
    const list = clamp((compact.value ? null : preferredList) ?? (isProvince ? 520 : compact.value ? 280 : 300), listBounds);
    const listSpace = isListCollapsed ? railWidth : list;
    const categoryBounds = { min: categoryMinimum, max: Math.max(categoryMinimum, available - listSpace) };
    return { category, categoryBounds, list, listBounds, map: Math.max(1, workspaceWidth.value - categorySpace - listSpace) };
  }

  const current = computed(() => layout(province.value, listCollapsed.value));
  const mapWidth = computed(() => current.value.map);
  const nationalViewportWidth = computed(() => layout(false, nationalCollapsed.value).map);
  const width = computed(() => current.value.list);
  const categoryWidth = computed(() => current.value.category);
  const bounds = computed(() => current.value.listBounds);
  const categoryBounds = computed(() => current.value.categoryBounds);
  let observer;
  let pointer = null;
  let frame = 0;
  let refreshTimer = 0;

  function measure() {
    viewportWidth.value = window.innerWidth;
    if (workspaceRef.value) workspaceWidth.value = workspaceRef.value.clientWidth;
  }

  function panel(kind) {
    return kind === 'category'
      ? { range: categoryBounds.value, width: categoryWidth.value, preference: preferredCategory }
      : { range: bounds.value, width: width.value, preference: listPreference() };
  }

  function end(event, cancel = false) {
    if (!pointer || (event?.pointerId != null && event.pointerId !== pointer.id)) return;
    const active = pointer;
    pointer = null;
    resizing.value = '';
    cancelAnimationFrame(frame);
    if (cancel || event?.type === 'pointercancel') active.preference.value = active.previous;
    else if (event?.type === 'pointerup') active.preference.value = clamp(active.width + active.x - event.clientX, active.range);
    if (active.grip.hasPointerCapture(active.id)) active.grip.releasePointerCapture(active.id);
  }

  function cancel() { end(null, true); }

  function start(event, kind) {
    if (event.button !== 0 || !event.isPrimary || unavailable.value) return;
    cancel();
    measure();
    const active = panel(kind);
    const grip = event.currentTarget;
    pointer = { ...active, previous: active.preference.value, id: event.pointerId, x: event.clientX, grip };
    resizing.value = kind;
    grip.focus({ preventScroll: true });
    grip.setPointerCapture(event.pointerId);
  }

  function move(event) {
    if (pointer?.id !== event.pointerId) return;
    const active = pointer;
    const proposed = active.width + active.x - event.clientX;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => { active.preference.value = clamp(proposed, active.range); });
  }

  function reset(kind) {
    if (!unavailable.value) panel(kind).preference.value = null;
  }

  function keydown(event, kind) {
    if (event.key === 'Escape' && pointer) {
      event.preventDefault();
      event.stopPropagation();
      cancel();
      return;
    }
    if (unavailable.value || !['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Enter'].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.key === 'Enter') return reset(kind);
    measure();
    const { range, width: currentWidth, preference } = panel(kind);
    const direction = event.key === 'ArrowLeft' ? 1 : -1;
    const desired = event.key === 'Home' ? range.min : event.key === 'End' ? range.max : currentWidth + direction * (event.shiftKey ? 80 : 20);
    preference.value = clamp(desired, range);
  }

  function measureWindow() { cancel(); measure(); }

  watch([width, categoryWidth, categoryCollapsed, listCollapsed], () => {
    window.clearTimeout(refreshTimer);
    refreshTimer = window.setTimeout(() => nextTick(onResize), 60);
  });
  watch([province, categoryCollapsed, listCollapsed], cancel);
  watch(workspaceRef, (workspace, previous) => {
    if (previous) observer?.unobserve(previous);
    if (workspace) observer?.observe(workspace);
    measure();
  });
  onMounted(() => {
    watch(unavailable, cancel);
    observer = new ResizeObserver(measure);
    if (workspaceRef.value) observer.observe(workspaceRef.value);
    window.addEventListener('resize', measureWindow);
    window.addEventListener('blur', cancel);
    measure();
  });
  onBeforeUnmount(() => {
    cancel();
    observer?.disconnect();
    window.removeEventListener('resize', measureWindow);
    window.removeEventListener('blur', cancel);
    window.clearTimeout(refreshTimer);
  });

  return { workspaceRef, width, categoryWidth, bounds, categoryBounds, mapWidth, compact, unavailable, nationalViewportWidth, resizing, start, move, end, keydown, reset };
}
