/** Explicit document policy also reaches shared components teleported to body. */
export function installDesktopLayout(document) {
  const root = document.documentElement;
  const previous = root.getAttribute("data-platform-layout");
  root.setAttribute("data-platform-layout", "desktop");
  return () => {
    if (root.getAttribute("data-platform-layout") !== "desktop") return;
    if (previous === null) root.removeAttribute("data-platform-layout");
    else root.setAttribute("data-platform-layout", previous);
  };
}
