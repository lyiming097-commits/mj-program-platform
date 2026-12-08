import { createApp } from "vue";
import CrmApp from "./apps/crm/CrmApp.vue";
import CrmSearchableSelect from "./components/crm/CrmSearchableSelect.vue";
import { installCrmOverlayStack } from "./crm-overlay-stack";
import "./styles/index.css";

const app = createApp(CrmApp);
app.component("CrmSearchableSelect", CrmSearchableSelect);
app.mount("#app");

const stopCrmOverlayStack = installCrmOverlayStack();

if (import.meta.hot) {
  import.meta.hot.dispose(() => {
    stopCrmOverlayStack();
    app.unmount();
  });
}
