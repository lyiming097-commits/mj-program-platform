import { nextTick, onBeforeUnmount, ref, watch } from "vue";

const IMAGE_PREVIEW_LABEL = "查看图片原图";

export function useRichTextImagePreview() {
  const richTextRootRef = ref(null);
  const previewSource = ref("");
  let previousFocus = null;
  let previousSource = "";
  let observer = null;

  function decorateImages() {
    richTextRootRef.value?.querySelectorAll?.("img").forEach((image) => {
      image.tabIndex = 0;
      image.setAttribute("role", "button");
      image.setAttribute("aria-label", IMAGE_PREVIEW_LABEL);
      image.setAttribute("title", "点击查看大图");
    });
  }

  function openPreview(image) {
    const source = String(image?.getAttribute?.("src") || "").trim();
    if (!source) return;
    previousFocus = image;
    previousSource = source;
    previewSource.value = source;
  }

  function imageFromEvent(event) {
    const image = event.target?.closest?.("img");
    return image && richTextRootRef.value?.contains(image) ? image : null;
  }

  function handleImageClick(event) {
    const image = imageFromEvent(event);
    if (image) openPreview(image);
  }

  function handleImageKeydown(event) {
    if (!["Enter", " "].includes(event.key)) return;
    const image = imageFromEvent(event);
    if (!image) return;
    event.preventDefault();
    event.stopPropagation();
    openPreview(image);
  }

  function closePreview() {
    previewSource.value = "";
    const focusTarget = previousFocus?.isConnected
      ? previousFocus
      : [...(richTextRootRef.value?.querySelectorAll?.("img") || [])]
        .find((image) => image.getAttribute("src") === previousSource)
        || richTextRootRef.value?.querySelector?.('[contenteditable="true"]');
    previousFocus = null;
    previousSource = "";
    nextTick(() => {
      if (focusTarget?.isConnected) focusTarget.focus?.({ preventScroll: true });
    });
  }

  function observeRoot(root) {
    observer?.disconnect();
    observer = null;
    if (!root) return;
    decorateImages();
    if (typeof MutationObserver === "undefined") return;
    observer = new MutationObserver(decorateImages);
    observer.observe(root, { childList: true, subtree: true });
  }

  watch(richTextRootRef, observeRoot, { flush: "post" });

  onBeforeUnmount(() => {
    observer?.disconnect();
    observer = null;
  });

  return {
    richTextRootRef,
    previewSource,
    handleImageClick,
    handleImageKeydown,
    closePreview,
  };
}
