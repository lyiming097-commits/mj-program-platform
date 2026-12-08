import { watch } from "vue";

// Follow the outer drawer scroll boundary as well as the table's own viewport.
export function useExpenseTableHeading(viewportRef, headingRef, boundaryRef, enabledRef) {
  watch([viewportRef, headingRef, boundaryRef, enabledRef], ([viewport, heading, boundary, enabled], _previous, onCleanup) => {
    if (!enabled || !viewport || !heading || !boundary) return;
    const updateHeading = () => {
      const viewportTop = viewport.getBoundingClientRect().top + viewport.clientTop;
      const visibleTop = boundary.getBoundingClientRect().top + boundary.clientTop;
      const offset = Math.max(0, Math.min(visibleTop - viewportTop, viewport.clientHeight - heading.offsetHeight));
      heading.style.setProperty("--expense-heading-top", `${offset}px`);
    };
    boundary.addEventListener("scroll", updateHeading, { passive: true });
    boundary.addEventListener("toggle", updateHeading, true);
    const observer = new ResizeObserver(updateHeading);
    observer.observe(boundary);
    observer.observe(viewport);
    observer.observe(heading);
    updateHeading();
    onCleanup(() => {
      boundary.removeEventListener("scroll", updateHeading);
      boundary.removeEventListener("toggle", updateHeading, true);
      observer.disconnect();
      heading.style.removeProperty("--expense-heading-top");
    });
  }, { flush: "post" });
}
