import { api, type PushConfig, type PushTestResult } from "./api";

export type PushErrorCode =
  | "unsupported"
  | "insecure"
  | "denied"
  | "incomplete"
  | "failed";

export class PushError extends Error {
  code: PushErrorCode;

  constructor(code: PushErrorCode, message: string) {
    super(message);
    this.name = "PushError";
    this.code = code;
  }
}

export function pushSupported(): boolean {
  return (
    typeof navigator !== "undefined" &&
    "serviceWorker" in navigator &&
    typeof window !== "undefined" &&
    "PushManager" in window &&
    "Notification" in window
  );
}

export function pushSecure(): boolean {
  if (typeof window === "undefined") return false;
  return (
    window.isSecureContext ||
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1" ||
    window.location.hostname === "[::1]"
  );
}

export function urlBase64ToUint8Array(base64: string): Uint8Array<ArrayBuffer> {
  const padding = "=".repeat((4 - (base64.length % 4)) % 4);
  const normalized = (base64 + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = window.atob(normalized);
  const output = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i += 1) output[i] = raw.charCodeAt(i);
  return output;
}

export async function getPushConfig(): Promise<PushConfig> {
  return api.pushConfig();
}

export async function registerServiceWorker(): Promise<ServiceWorkerRegistration> {
  if (!pushSupported()) {
    throw new PushError("unsupported", "Web Push is not supported");
  }
  try {
    return await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  } catch (e: any) {
    throw new PushError("failed", e?.message || "service worker registration failed");
  }
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  try {
    const reg = await navigator.serviceWorker.getRegistration("/sw.js");
    if (!reg) return null;
    return await reg.pushManager.getSubscription();
  } catch {
    return null;
  }
}

export async function enablePush(): Promise<void> {
  if (!pushSupported()) {
    throw new PushError("unsupported", "Web Push is not supported");
  }
  if (!pushSecure()) {
    throw new PushError("insecure", "Web Push requires HTTPS or localhost");
  }

  let permission: NotificationPermission = Notification.permission;
  if (permission === "default") permission = await Notification.requestPermission();
  if (permission !== "granted") {
    throw new PushError("denied", "Notification permission was denied");
  }

  let config: PushConfig;
  try {
    config = await api.pushConfig();
  } catch (e: any) {
    throw new PushError("failed", e?.message || "could not load push config");
  }
  if (!config.public_key) {
    throw new PushError("failed", "server did not return a VAPID public key");
  }

  const reg = await registerServiceWorker();
  const key = urlBase64ToUint8Array(config.public_key);
  let sub = await reg.pushManager.getSubscription();
  if (!sub) {
    try {
      sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: key,
      });
    } catch (e: any) {
      throw new PushError("failed", e?.message || "push subscription failed");
    }
  }

  const json = sub.toJSON();
  const p256dh = json.keys?.p256dh;
  const auth = json.keys?.auth;
  if (!p256dh || !auth) {
    throw new PushError("incomplete", "browser subscription is missing keys");
  }
  try {
    await api.pushSubscribe({
      endpoint: sub.endpoint,
      keys: { p256dh, auth },
      user_agent: navigator.userAgent,
    });
  } catch (e: any) {
    throw new PushError("failed", e?.message || "could not save subscription");
  }
}

export async function disablePush(): Promise<boolean> {
  if (!pushSupported()) {
    throw new PushError("unsupported", "Web Push is not supported");
  }
  const reg = await navigator.serviceWorker.getRegistration("/sw.js");
  const sub = reg ? await reg.pushManager.getSubscription() : null;
  if (!sub) return false;
  const endpoint = sub.endpoint;
  await sub.unsubscribe();
  try {
    await api.pushUnsubscribe(endpoint);
  } catch (e: any) {
    throw new PushError("failed", e?.message || "could not remove subscription");
  }
  return true;
}

export async function testPush(): Promise<PushTestResult> {
  return api.pushTest();
}
