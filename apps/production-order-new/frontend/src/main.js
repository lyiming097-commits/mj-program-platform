import { createApp } from "vue";
import App from "./App.vue";
import { installCrmOverlayStack } from "./crm-overlay-stack";
import "./styles.css";

const app = createApp(App);
app.mount("#app");

const stopCrmOverlayStack = installCrmOverlayStack();

if (import.meta.hot) {
  import.meta.hot.dispose(() => {
    stopCrmOverlayStack();
    app.unmount();
  });
}
