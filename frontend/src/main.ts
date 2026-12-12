import { createApp } from "vue";
import { createPinia } from "pinia";
import { QueryClient, VueQueryPlugin } from "@tanstack/vue-query";
import { setWasmUrl } from "@lottiefiles/dotlottie-vue";
import App from "./App.vue";
import router from "./router";
import "./lib/i18n";
import { initTheme } from "./lib/theme";
import "./style.css";

setWasmUrl("/dotlottie-player.wasm");
initTheme();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 30_000, retry: 1 },
  },
});

createApp(App)
  .use(createPinia())
  .use(router)
  .use(VueQueryPlugin, { queryClient })
  .mount("#app");
