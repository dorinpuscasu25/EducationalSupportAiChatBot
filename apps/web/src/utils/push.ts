import { PushApi } from "@api/push";

// Web push in the browser: the service worker (public/sw.js), the permission
// prompt and this device's subscription. The server sends the notifications.

export type PushState =
  /** The browser cannot receive push (or the server has no keys). */
  | "unsupported"
  /** iPhone/iPad in Safari: push works only from the installed app. */
  | "needs-install"
  /** The user blocked notifications for this site. */
  | "denied"
  | "off"
  | "on";

export const isIos = () =>
  typeof navigator !== "undefined" &&
  (/iPad|iPhone|iPod/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1));

export const isStandalone = () =>
  typeof window !== "undefined" &&
  (window.matchMedia?.("(display-mode: standalone)").matches ||
    (navigator as Navigator & { standalone?: boolean }).standalone === true);

const browserSupportsPush = () =>
  typeof window !== "undefined" &&
  "serviceWorker" in navigator &&
  "PushManager" in window &&
  "Notification" in window;

/** Register the service worker once, at startup. */
export function registerServiceWorker() {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) return;
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => undefined);
  });
}

async function currentSubscription() {
  const registration = await navigator.serviceWorker.ready;
  return registration.pushManager.getSubscription();
}

/** Whether this device receives notifications, or why it cannot. */
export async function pushState(serverEnabled: boolean): Promise<PushState> {
  if (!browserSupportsPush()) {
    return isIos() && !isStandalone() ? "needs-install" : "unsupported";
  }
  if (!serverEnabled) return "unsupported";
  if (Notification.permission === "denied") return "denied";
  if (Notification.permission !== "granted") return "off";
  return (await currentSubscription()) ? "on" : "off";
}

function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const padded = (base64url + "=".repeat((4 - (base64url.length % 4)) % 4))
    .replace(/-/g, "+")
    .replace(/_/g, "/");
  const raw = atob(padded);
  const bytes = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

/**
 * Ask for permission (it must follow a click, or iOS refuses) and subscribe
 * this device. Returns the resulting state.
 */
export async function enablePush(publicKey: string): Promise<PushState> {
  const permission = await Notification.requestPermission();
  if (permission !== "granted")
    return permission === "denied" ? "denied" : "off";
  const registration = await navigator.serviceWorker.ready;
  const subscription =
    (await registration.pushManager.getSubscription()) ??
    (await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: keyBytes(publicKey),
    }));
  await PushApi.subscribe(subscription.toJSON());
  return "on";
}

/** Stop notifications on this device (and forget it on the server). */
export async function disablePush(): Promise<void> {
  if (!browserSupportsPush()) return;
  const subscription = await currentSubscription();
  if (!subscription) return;
  await PushApi.unsubscribe(subscription.endpoint).catch(() => undefined);
  await subscription.unsubscribe();
}

/**
 * On sign-out, the next person on this device must not get this user's
 * notifications. Best effort, and never blocks signing out.
 */
export function forgetPushOnSignOut(): Promise<void> {
  if (!browserSupportsPush() || !navigator.serviceWorker.controller) {
    return Promise.resolve();
  }
  return Promise.race([
    disablePush().catch(() => undefined),
    new Promise<void>((resolve) => setTimeout(resolve, 1500)),
  ]);
}
