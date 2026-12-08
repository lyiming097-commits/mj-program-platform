<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref } from "vue";
import CrmWorkspace from "@/components/crm/CrmWorkspace.vue";
import SessionGuard from "@/components/layout/SessionGuard.vue";
import { CRM_PATH } from "@/config";
import {
  getCurrentPath,
  GLOBAL_FILTER_DISMISS_EVENT,
  requestMobileBack,
  ROUTE_CHANGE_EVENT,
} from "@/router-lite";

const routePath = ref(getCurrentPath());
const isCrmPage = computed(() => isCrmRoute(routePath.value));
const CrmCustomerCreateEmbed = defineAsyncComponent(() => import('./CrmCustomerCreateEmbed.vue'));
const customerCreateEmbed = window.parent !== window
  && new URLSearchParams(window.location.search).get('presentation') === 'customer-create';

function isCrmRoute(path) {
  return path === CRM_PATH || path.startsWith(`${CRM_PATH}/`);
}

function redirectOutsideCrm(path) {
  if (!isCrmRoute(path)) {
    window.location.replace("/auth/");
  }
}

function updateRoutePath(event) {
  const nextPath = event?.detail?.path || getCurrentPath();
  routePath.value = nextPath;
  redirectOutsideCrm(nextPath);
}

function isPhoneViewport() {
  return window.matchMedia?.("(max-width: 767px)")?.matches;
}

function handlePopState(event) {
  if (isPhoneViewport() && requestMobileBack()) {
    window.history.pushState({}, "", routePath.value);
    return;
  }
  updateRoutePath(event);
}

function isInsideFilterSurface(target) {
  return Boolean(target?.closest?.([
    ".crm-filter-menu",
    ".crm-filter-trigger",
    ".crm-phone-filter-toggle",
    ".crm-phone-filter-trigger",
    ".crm-phone-filter-float",
    ".crm-view-filter",
    ".crm-opp-filter",
    "[data-crm-filter-surface]",
    "[data-visit-filter]",
    "[data-keyboard-menu]",
    "[data-participant-picker]",
    "[data-stats-date-picker]",
    "[data-stats-dept-picker]",
    "[data-reg-customer-picker]",
    "[data-reg-purpose-picker]",
    "[data-reg-department-picker]",
    "[data-opp-customer-picker]",
    "[data-integrator-picker]",
    "[data-work-log-inbox]",
  ].join(",")));
}

function dispatchGlobalFilterDismiss(event) {
  const target = event?.target;
  if (isInsideFilterSurface(target)) return;
  window.dispatchEvent(new CustomEvent(GLOBAL_FILTER_DISMISS_EVENT, {
    detail: {
      sourceType: event?.type || "",
    },
  }));
}

onMounted(() => {
  window.addEventListener(ROUTE_CHANGE_EVENT, updateRoutePath);
  window.addEventListener("popstate", handlePopState);
  window.addEventListener("pointerdown", dispatchGlobalFilterDismiss, true);
  window.addEventListener("touchstart", dispatchGlobalFilterDismiss, true);
  window.addEventListener("wheel", dispatchGlobalFilterDismiss, true);
  redirectOutsideCrm(routePath.value);
});

onBeforeUnmount(() => {
  window.removeEventListener(ROUTE_CHANGE_EVENT, updateRoutePath);
  window.removeEventListener("popstate", handlePopState);
  window.removeEventListener("pointerdown", dispatchGlobalFilterDismiss, true);
  window.removeEventListener("touchstart", dispatchGlobalFilterDismiss, true);
  window.removeEventListener("wheel", dispatchGlobalFilterDismiss, true);
});
</script>

<template>
  <CrmCustomerCreateEmbed v-if="isCrmPage && customerCreateEmbed" />
  <div v-else-if="isCrmPage" class="flex h-screen min-h-screen flex-col overflow-hidden bg-slate-100 text-slate-900">
    <SessionGuard workspace />
    <CrmWorkspace />
  </div>
</template>
