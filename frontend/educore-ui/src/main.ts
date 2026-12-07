import { createPinia } from "pinia";
import PrimeVue from "primevue/config";
import ToastService from "primevue/toastservice";
import { createApp } from "vue";
import App from "@/app/App.vue";
import { router } from "@/app/router";
import { listenForInstall, registerServiceWorker } from "@/core/pwa/install";
import { EduCorePreset } from "@/styles/preset";
import "@/styles/main.css";

// installing as an app on a computer or phone (the browser's offer comes early: caught before the app mounts)
listenForInstall();
registerServiceWorker();

createApp(App)
  .use(createPinia())
  .use(router)
  .use(PrimeVue, {
    theme: {
      preset: EduCorePreset,
      options: {
        darkModeSelector: ".app-dark",
        // matches the layer order declared in styles/main.css
        cssLayer: { name: "primevue", order: "theme, base, primevue" },
      },
    },
  })
  .use(ToastService)
  .mount("#app");
