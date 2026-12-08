import { onBeforeUnmount, onMounted, ref } from "vue";

export const DEVELOPMENT_VERSION_FIELDS = Object.freeze([
  { kind: "structure", key: "developmentVersions.structure", label: "结构图纸" },
  { kind: "circuit", key: "developmentVersions.circuit", label: "电路图纸" },
  { kind: "firmware", key: "developmentVersions.firmware", label: "固件程序" },
  { kind: "schematic", key: "developmentVersions.schematic", label: "原理图" },
]);

export function useDevelopmentVersionsDesktop() {
  const query = window.matchMedia("(min-width: 768px)");
  const desktop = ref(query.matches);
  const update = event => { desktop.value = event.matches; };
  onMounted(() => query.addEventListener("change", update));
  onBeforeUnmount(() => query.removeEventListener("change", update));
  return desktop;
}
