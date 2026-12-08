import { shallowRef, watch } from "vue";

// <col> does not resolve mixed percentage/pixel calc() widths consistently.
// Measure the table so pinned columns stay fixed while the other columns grow.
export function useExpenseTableWidth(table) {
  const width = shallowRef(0);
  watch(table, (element, _previous, onCleanup) => {
    if (!element || typeof ResizeObserver === "undefined") return;
    // Observe the containing viewport, never the table whose columns we change.
    // This avoids a width feedback loop from table border/rounding differences.
    const viewport = element.parentElement;
    const measure = () => { width.value = Math.max(0, viewport.clientWidth - 1); };
    const observer = new ResizeObserver(measure);
    observer.observe(viewport);
    measure();
    onCleanup(() => observer.disconnect());
  }, { flush: "post" });
  return width;
}
