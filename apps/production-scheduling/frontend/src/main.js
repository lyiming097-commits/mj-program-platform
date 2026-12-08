import { createApp } from "vue";
import App from "./App.vue";
import "./styles.css";
import formValidation from "./validation/index.js";

createApp(App).use(formValidation).mount("#app");
