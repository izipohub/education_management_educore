import { ref } from "vue";

/**
 * Installing EduCore as an app (PWA): the browser offers it (Chrome and Edge on computers and Android) with
 * "beforeinstallprompt", caught at start-up so the top bar can show "Install app". Safari on iPhone and iPad has
 * no such offer: there it is Share, then "Add to Home Screen".
 */
interface InstallPrompt extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

export const installable = ref<InstallPrompt | null>(null);

export function standalone(): boolean {
  return window.matchMedia?.("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true;
}

export function listenForInstall() {
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installable.value = event as InstallPrompt;
  });
  window.addEventListener("appinstalled", () => (installable.value = null));
}

export async function install(): Promise<boolean> {
  const offer = installable.value;
  if (!offer) return false;
  await offer.prompt();
  const { outcome } = await offer.userChoice;
  installable.value = null;
  return outcome === "accepted";
}

/** the service worker, in the built app only (in development it would keep stale code) */
export function registerServiceWorker() {
  if (import.meta.env.PROD && "serviceWorker" in navigator) {
    window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => undefined));
  }
}
