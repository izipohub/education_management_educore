import { get, post } from "@/core/api/client";

/**
 * What comes by email and as push notices (educore.api.v1.notifications). Formal notices (decisions about the
 * person, legal deadlines) are always emailed; the inbox in the app always gets everything.
 */
const API = "educore.api.v1.notifications";

export interface Topic {
  key: string;
  label: string;
  description: string;
  email: boolean;
  push: boolean;
}
export interface Device {
  name: string;
  device: string | null;
  creation: string;
  last_sent: string | null;
  endpoint_hash: string;
}
export interface Settings {
  chooses: boolean;
  topics: Topic[];
  devices: Device[];
  push_key: string;
}

export const getSettings = () => get<Settings>(`${API}.settings`);
export const saveSettings = (topics: Topic[]) =>
  post<Settings>(`${API}.save_settings`, {
    email_off: JSON.stringify(topics.filter((t) => !t.email).map((t) => t.key)),
    push_off: JSON.stringify(topics.filter((t) => !t.push).map((t) => t.key)),
  });
export const removeDevice = (name: string) => post<Settings>(`${API}.unsubscribe`, { name });
export const testPush = () => post<{ sent: number }>(`${API}.test_push`);

/** Push works here: a service worker, PushManager and notifications (not Safari on iPhone unless installed) */
export function pushSupported(): boolean {
  return typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

/** the VAPID public key (base64url) as the bytes PushManager wants */
export function keyBytes(key: string): Uint8Array {
  const padded = (key + "=".repeat((4 - (key.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
}

/** "Chrome on Windows", "Safari on iPhone": the name a person sees for this device */
export function deviceName(ua: string = navigator.userAgent): string {
  const browser = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const system = /iPhone/.test(ua)
    ? "iPhone"
    : /iPad/.test(ua)
      ? "iPad"
      : /Android/.test(ua)
        ? "Android"
        : /Windows/.test(ua)
          ? "Windows"
          : /Mac OS X/.test(ua)
            ? "Mac"
            : /Linux/.test(ua)
              ? "Linux"
              : "";
  return system ? `${browser} on ${system}` : browser;
}

async function sha256(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function registration(): Promise<ServiceWorkerRegistration | null> {
  if (!pushSupported()) return null;
  return (await navigator.serviceWorker.getRegistration()) ?? null;
}

/** this device's subscription, as the endpoint hash the server lists it by (null when push is off here) */
export async function thisDevice(): Promise<string | null> {
  const sub = await (await registration())?.pushManager.getSubscription();
  return sub ? sha256(sub.endpoint) : null;
}

/** ask the browser, then register this device with the server */
export async function pushOn(key: string): Promise<Settings> {
  const reg = (await registration()) ?? (await navigator.serviceWorker.register("/sw.js"));
  if ((await Notification.requestPermission()) !== "granted") {
    throw new Error("Notices are blocked for EduCore in this browser's settings");
  }
  const sub = (await reg.pushManager.getSubscription()) ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) as BufferSource }));
  return post<Settings>(`${API}.subscribe`, { subscription: JSON.stringify(sub.toJSON()), device: deviceName() });
}

/** stop push on this device, here and on the server */
export async function pushOff(): Promise<Settings> {
  const sub = await (await registration())?.pushManager.getSubscription();
  const endpoint = sub?.endpoint;
  await sub?.unsubscribe();
  return post<Settings>(`${API}.unsubscribe`, endpoint ? { endpoint } : {});
}
