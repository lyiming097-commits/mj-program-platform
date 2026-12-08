import { createRouter, createWebHashHistory } from "vue-router";
import { shallowRef } from "vue";
import { useAuthStore } from "../stores/auth";
import { installPortalNavigation } from "./portal-navigation";

export const drawerRouteClosing = shallowRef(false);
const DRAWER_CLOSE_DURATION_MS = 190;

// The portal uses a real pathname; business routes retain the existing hash router.
if (window.location.pathname.replace(/\/+$/, "") === "/maijie-mall/suggestions" && !window.location.hash) {
  window.history.replaceState(window.history.state, "", `${window.location.pathname}${window.location.search}#/suggestions`);
}
const routes = [
  { path: "/suggestions", name: "SoftwareSuggestions", component: () => import("../pages/SoftwareSuggestions.vue"), meta: { title: "本软件优化建议", workspace: "suggestions" } },
  { path: "/", redirect: "/mall" },
  { path: "/fallback-materials", name: "FallbackMaterials", component: () => import("../pages/FallbackMaterials.vue"), meta: { title: "兜底库", perm: ["fallback_price.view", "fallback_price.manage"], workspace: "fallback-materials" } },
  { path: "/mall", name: "MallHome", component: () => import("../pages/MallHome.vue"), meta: { title: "迈杰商城", perm: "mall.menu", workspace: "mall" } },
  { path: "/product-proposals", name: "ProductProposals", component: () => import("../pages/ProductProposals.vue"), meta: { title: "产品提议", perm: "mall.menu", workspace: "product-proposals" } },
  { path: "/solution-mall", redirect: "/mall" },
  { path: "/cart", name: "CartList", component: () => import("../pages/CartList.vue"), meta: { title: "购物车", perm: "mall.menu", drawer: true, drawerBase: "mall" } },
  { path: "/product/:id", name: "ProductDetail", component: () => import("../pages/ProductDetail.vue"), meta: { title: "商品详情", perm: "mall.menu", drawer: true, drawerBase: "mall" } },
  { path: "/projects", name: "MyProjects", component: () => import("../pages/MySolutions.vue"), meta: { title: "我的项目", perm: "opportunity.menu", workspace: "projects" } },
  { path: "/project-products", name: "ProjectProducts", component: () => import("../pages/ProjectProducts.vue"), meta: { title: "项目产品统计", perm: "opportunity.menu", workspace: "project-products" } },
  { path: "/projects/anomaly-reviews", name: "SolutionAnomalyReviews", component: () => import("../pages/SolutionAnomalyReviews.vue"), meta: { title: "异常审核", perm: ["solution.anomaly.review", "solution.anomaly.review.edit", "solution.anomaly.review.revoke", "solution.anomaly.note.sales_manager", "solution.anomaly.note.sales_supervisor", "solution.anomaly.note.business", "solution.anomaly.note.finance"], workspace: "anomaly-reviews" } },
  { path: "/projects/presales", redirect: (to) => ({ path: "/projects", query: to.query }) },
  { path: "/projects/history", redirect: (to) => ({ path: "/projects", query: to.query }) },
  { path: "/my-solutions", redirect: (to) => ({ path: "/projects", query: to.query }) },
  { path: "/solution-templates", name: "SolutionTemplates", component: () => import("../pages/SolutionTemplates.vue"), meta: { title: "方案模板", perm: "opportunity.menu", workspace: "templates" } },
  { path: "/solution-templates/:templateId/edit", name: "SolutionTemplateEdit", component: () => import("../pages/SolutionDetail.vue"), meta: { title: "方案模板", perm: "opportunity.menu", drawer: true, drawerBase: "templates", drawerLevel: 1, drawerSize: "92%" } },
  { path: "/opportunity/:id", name: "OpportunityDetail", component: () => import("../pages/OpportunityDetail.vue"), meta: { title: "商机详情", perm: "opportunity.menu", drawer: true, drawerBase: "projects", drawerLevel: 2, drawerSize: "72%" } },
  { path: "/opportunity/:opportunityId/solution/:solutionId?", name: "SolutionDetail", component: () => import("../pages/SolutionDetail.vue"), meta: { title: "项目详情", perm: "opportunity.menu", drawer: true, drawerBase: "projects", drawerLevel: 1, drawerSize: "84%" } },
  { path: "/solution-reviews", redirect: { path: "/projects", query: { scope: "mine" } } },
  { path: "/admin/products", redirect: "/admin/discount-products" },
  { path: "/admin/discount-products", name: "DiscountProductManage", component: () => import("../pages/DiscountProductManage.vue"), meta: { title: "折扣商品管理", perm: "product.admin", workspace: "discount-products" } },
  { path: "/admin/discount-products/edit/:id?", name: "DiscountProductEdit", component: () => import("../pages/TempProductEdit.vue"), meta: { title: "折扣商品维护", perm: "product.admin", drawer: true, drawerBase: "discount-products" } },
  { path: "/admin/custom-products", name: "CustomProductManage", component: () => import("../pages/DiscountProductManage.vue"), meta: { title: "定制商品管理", perm: "product.admin", workspace: "custom-products" } },
  { path: "/admin/custom-products/edit/:id?", name: "CustomProductEdit", component: () => import("../pages/TempProductEdit.vue"), meta: { title: "定制商品维护", perm: "product.admin", drawer: true, drawerBase: "custom-products" } },
  { path: "/admin/mall-categories", name: "MallCategoryManage", component: () => import("../pages/MallCategoryManage.vue"), meta: { title: "商城类目", perm: "catalog.admin", workspace: "catalogs" } },
  { path: "/opportunities", name: "OpportunityList", component: () => import("../pages/OpportunityList.vue"), meta: { title: "商机列表", perm: "opportunity.menu", drawer: true, drawerBase: "projects" } },
  { path: "/system/roles", name: "SystemRoles", component: () => import("../pages/SystemRoles.vue"), meta: { title: "权限设置", perm: "system.menu", workspace: "permissions" } },
  { path: "/system/mall-price-password", name: "MallPricePasswordSettings", component: () => import("../pages/MallPricePasswordSettings.vue"), meta: { title: "密码设置", perm: "system.menu", workspace: "price-password" } },
  { path: "/system/users", name: "SystemUsers", component: () => import("../pages/SystemUsers.vue"), meta: { title: "用户管理", perm: "system.menu", drawer: true, drawerBase: "permissions" } },
  { path: "/audit-logs", name: "AuditLogs", component: () => import("../pages/AuditLogs.vue"), meta: { title: "审计日志", perm: "audit.menu", drawer: true, drawerBase: "permissions" } },
  { path: "/temp-products", name: "TempProducts", component: () => import("../pages/TempProducts.vue"), meta: { title: "临时商品", perm: "temp_product.edit", workspace: "temp-products" } },
  { path: "/temp-products/review", name: "TempProductReview", component: () => import("../pages/TempProductReview.vue"), meta: { title: "商品审核", perm: "temp_product.review", workspace: "temp-review" } },
  { path: "/temp-products/edit/:id?", name: "TempProductEdit", component: () => import("../pages/TempProductEdit.vue"), meta: { title: "临时商品维护", perm: "temp_product.edit", drawer: true, drawerBase: "temp-products" } },
  { path: "/temp-products/:id", name: "TempProductDetail", component: () => import("../pages/TempProductDetail.vue"), meta: { title: "临时商品详情", perm: "temp_product.edit", drawer: true, drawerBase: "temp-products" } },
  { path: "/access-denied", name: "AccessDenied", component: () => import("../pages/AccessDenied.vue"), meta: { title: "无访问权限" } },
];
const router = createRouter({ history: createWebHashHistory(), routes });
const portalNavigation = installPortalNavigation(router);
router.beforeEach(async (to) => {
  const isCurrentNavigation = portalNavigation.captureNavigation(to);
  document.title = `${to.meta.title || "迈杰商城"} - 迈杰教育科技`;
  const requiredPermission = to.meta.perm;
  if (!requiredPermission) return true;
  const authStore = useAuthStore();
  if (!authStore.user) await authStore.fetchUserInfo();
  if (!isCurrentNavigation()) return false;
  if (!(Array.isArray(requiredPermission) ? requiredPermission : [requiredPermission]).some(code => authStore.hasPermission(code))) {
    return { path: "/access-denied", query: { from: to.fullPath }, replace: true };
  }
  return true;
});
router.beforeResolve(async (to, from) => {
  if (from.meta.drawer === true && to.meta.drawer !== true) {
    drawerRouteClosing.value = true;
    await new Promise((resolve) => window.setTimeout(resolve, DRAWER_CLOSE_DURATION_MS));
  }
});
router.afterEach((to, from, failure) => {
  drawerRouteClosing.value = false;
  if (failure) return;
  const url = new URL(window.location.href);
  if (to.name === "SoftwareSuggestions") {
    url.pathname = "/maijie-mall/suggestions/";
    if (Object.keys(to.query).length) url.search = new URLSearchParams(to.query).toString();
  } else if (url.pathname.replace(/\/+$/, "") === "/maijie-mall/suggestions") {
    url.pathname = "/maijie-mall/";
    url.search = "";
  }
  window.history.replaceState(window.history.state, "", url);
});
router.onError(() => { drawerRouteClosing.value = false; });
if (import.meta.hot) import.meta.hot.dispose(portalNavigation.dispose);
export default router;
