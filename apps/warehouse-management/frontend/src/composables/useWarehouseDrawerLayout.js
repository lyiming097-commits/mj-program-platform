import { onBeforeUnmount, watch } from "vue";
import { drawerAvailableWidth, drawerContentWidth, drawerWidth, isVisibleDrawerContent } from "@/utils/drawerLayout.js";

// Only the local content host reaches into its own shared panel. The shared
// backdrop, focus handling and modal lifecycle remain owned by PlatformDetailDrawer.
export function useWarehouseDrawerLayout(content) {
  let dispose = () => {};
  watch(content, root => {
    dispose();
    dispose = () => {};
    if (!root) return;
    const panel = root.closest(".platform-detail-drawer-panel");
    if (!panel) return;
    const sidebar = document.querySelector(".wm-sidebar-shell")
      || document.querySelector(".wm-sidebar-navigation");
    let frame = 0;
    let lastWidth = -1;
    let lastAvailableWidth = -1;
    let widestContentWidth = 0;
    const observed = new Set();
    const resize = new ResizeObserver(schedule);
    const mutations = new MutationObserver(schedule);

    function schedule() {
      if (!frame) frame = requestAnimationFrame(measure);
    }

    function measure() {
      frame = 0;
      if (!root.isConnected) return;
      const targets = new Set([root, ...root.querySelectorAll("table, [data-warehouse-drawer-width]")]
        .filter(element => isVisibleDrawerContent(element, root)));
      if (sidebar) targets.add(sidebar);
      for (const element of observed) {
        if (!targets.has(element)) { resize.unobserve(element); observed.delete(element); }
      }
      for (const element of targets) {
        if (!observed.has(element)) { resize.observe(element); observed.add(element); }
      }
      // Keep the largest visible content requirement for this opening, before
      // clipping to the workspace. Resizing back restores it without tab jitter.
      widestContentWidth = Math.max(widestContentWidth, drawerContentWidth(root));
      const workspace = {
        viewportWidth: document.documentElement.clientWidth,
        sidebarRight: sidebar?.getBoundingClientRect().right || 0,
      };
      const availableWidth = drawerAvailableWidth(workspace);
      if (availableWidth !== lastAvailableWidth) {
        // Clamp immediately even while width is transitioning, so a smaller
        // viewport or wider sidebar cannot be covered by the outgoing width.
        panel.style.setProperty("--wm-detail-drawer-available-width", `${availableWidth}px`);
        lastAvailableWidth = availableWidth;
      }
      const width = drawerWidth({
        ...workspace,
        contentWidth: widestContentWidth,
      });
      if (width !== lastWidth) {
        panel.style.setProperty("--wm-detail-drawer-width", `${width}px`);
        lastWidth = width;
      }
    }

    panel.classList.add("wm-detail-drawer-panel");
    mutations.observe(root, { subtree: true, childList: true, characterData: true, attributes: true,
      attributeFilter: ["style", "class", "hidden", "aria-hidden", "data-warehouse-drawer-width"] });
    if (sidebar) mutations.observe(sidebar, { attributes: true, attributeFilter: ["style", "class", "hidden"] });
    window.addEventListener("resize", schedule);
    // The first measurement is synchronous to avoid initially opening at 50vw.
    measure();
    dispose = () => {
      cancelAnimationFrame(frame);
      resize.disconnect();
      mutations.disconnect();
      window.removeEventListener("resize", schedule);
      panel.classList.remove("wm-detail-drawer-panel");
      panel.style.removeProperty("--wm-detail-drawer-width");
      panel.style.removeProperty("--wm-detail-drawer-available-width");
    };
  }, { flush: "post" });
  onBeforeUnmount(() => dispose());
}
