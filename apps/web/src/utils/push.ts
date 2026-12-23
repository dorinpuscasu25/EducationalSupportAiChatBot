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
  /** The local subscription could not be registered with the server. */
  | "sync-error"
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
  if (
    typeof window === "undefined" ||
    !window.isSecureContext ||
    !("serviceWorker" in navigator)
  )
    return;
  const register = () => {
    void navigator.serviceWorker
      .register("/sw.js", { updateViaCache: "none" })
      .catch(() => undefined);
  };
  if (document.readyState === "complete") register();
  else window.addEventListener("load", register, { once: true });
}

async function currentSubscription() {
  const registration = await readyRegistration();
  return registration.pushManager.getSubscription();
}

async function readyRegistration(): Promise<ServiceWorkerRegistration> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      navigator.serviceWorker.ready,
      new Promise<never>((_, reject) => {
        timer = setTimeout(
          () => reject(new Error("service_worker_not_ready")),
          10000,
        );
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

/** Whether this device receives notifications, or why it cannot. */
export async function pushState(serverEnabled: boolean): Promise<PushState> {
  if (isIos() && !isStandalone()) return "needs-install";
  if (!browserSupportsPush()) {
    return "unsupported";
  }
  if (!serverEnabled) return "unsupported";
  if (Notification.permission === "denied") return "denied";
  if (Notification.permission !== "granted") return "off";
  const subscription = await currentSubscription();
  if (!subscription) return "off";
  // The installed app may have a different subscription after reinstalling,
  // browser cleanup or signing in as another user. Local permission alone
  // must never be reported as a working server registration.
  try {
    await PushApi.subscribe(subscription.toJSON());
    return "on";
  } catch {
    return "sync-error";
  }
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
export async function enablePush(
  publicKey: string,
  renew = false,
): Promise<PushState> {
  if (!publicKey) throw new Error("push_not_configured");
  const permission = await Notification.requestPermission();
  if (permission !== "granted")
    return permission === "denied" ? "denied" : "off";
  const registration = await readyRegistration();
  let existing = await registration.pushManager.getSubscription();
  let oldEndpoint: string | undefined;
  if (renew) {
    await registration.update().catch(() => undefined);
    if (existing) {
      if (!(await existing.unsubscribe())) throw new Error("push_renew_failed");
      oldEndpoint = existing.endpoint;
      existing = null;
    }
  }
  const subscription =
    existing ??
    (await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: keyBytes(publicKey),
    }));
  await PushApi.subscribe(subscription.toJSON());
  if (oldEndpoint && oldEndpoint !== subscription.endpoint) {
    await PushApi.unsubscribe(oldEndpoint).catch(() => undefined);
  }
  return "on";
}

/** Test OS notification display independently of remote push delivery. */
export async function testLocalNotification(): Promise<void> {
  if (!browserSupportsPush() || Notification.permission !== "granted")
    throw new Error("notification_not_permitted");
  const registration = await readyRegistration();
  await registration.showNotification("Asistent Academie — test local", {
    body: "Dacă vezi acest mesaj, iPhone-ul poate afișa notificările aplicației.",
    icon: "/icons/icon-192.png",
    tag: `local-test-${Date.now()}`,
    data: { url: "/settings" },
  });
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
