import { createApp } from "vue";
import App from "./App.vue";
import LegacyEntry from "./components/LegacyEntry.vue";
import "./styles.css";

createApp(window.location.pathname === "/after-sales-2/legacy/" ? LegacyEntry : App).mount("#app");
