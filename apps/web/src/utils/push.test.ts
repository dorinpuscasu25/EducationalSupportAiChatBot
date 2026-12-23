import { afterEach, expect, test, vi } from "vitest";
import {
  enablePush,
  pushState,
  registerServiceWorker,
  testLocalNotification,
} from "./push";
import { PushApi } from "@api/push";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

test("iPhone in browser mode requires installation even when push APIs exist", async () => {
  vi.stubGlobal("navigator", { userAgent: "iPhone", serviceWorker: {} });
  vi.stubGlobal("Notification", { permission: "default" });
  vi.stubGlobal("PushManager", {});
  expect(await pushState(true)).toBe("needs-install");
});

test("registers the worker when the app starts after the load event", async () => {
  vi.stubGlobal("isSecureContext", true);
  vi.spyOn(document, "readyState", "get").mockReturnValue("complete");
  const register = vi.fn().mockResolvedValue({});
  vi.stubGlobal("navigator", { serviceWorker: { register } });
  registerServiceWorker();
  expect(register).toHaveBeenCalledWith("/sw.js", { updateViaCache: "none" });
});

function device() {
  const old = {
    endpoint: "https://push.test/old",
    toJSON: () => ({
      endpoint: "https://push.test/old",
      keys: { p256dh: "key", auth: "auth" },
    }),
    unsubscribe: vi.fn().mockResolvedValue(true),
  };
  const fresh = {
    ...old,
    endpoint: "https://push.test/new",
    toJSON: () => ({
      endpoint: "https://push.test/new",
      keys: { p256dh: "newkey", auth: "auth" },
    }),
  };
  const registration = {
    update: vi.fn().mockResolvedValue(undefined),
    showNotification: vi.fn().mockResolvedValue(undefined),
    pushManager: {
      getSubscription: vi.fn().mockResolvedValue(old),
      subscribe: vi.fn().mockResolvedValue(fresh),
    },
  };
  vi.stubGlobal("navigator", {
    userAgent: "browser",
    serviceWorker: { ready: Promise.resolve(registration) },
  });
  vi.stubGlobal("PushManager", {});
  vi.stubGlobal("Notification", {
    permission: "granted",
    requestPermission: vi.fn().mockResolvedValue("granted"),
  });
  const save = vi.spyOn(PushApi, "subscribe").mockResolvedValue(undefined);
  const remove = vi.spyOn(PushApi, "unsubscribe").mockResolvedValue(undefined);
  return { old, fresh, registration, save, remove };
}

test("reports on only after the current device is registered on the server", async () => {
  const { old, save } = device();
  expect(await pushState(true)).toBe("on");
  expect(save).toHaveBeenCalledWith(old.toJSON());
});

test("a local subscription with a failed server registration is not on", async () => {
  const { save } = device();
  save.mockRejectedValue(new Error("offline"));
  expect(await pushState(true)).toBe("sync-error");
});

test("a missing local subscription is off even with permission granted", async () => {
  const { registration, save } = device();
  registration.pushManager.getSubscription.mockResolvedValue(null);
  expect(await pushState(true)).toBe("off");
  expect(save).not.toHaveBeenCalled();
});

test("repair renews the subscription and saves it before removing the old endpoint", async () => {
  const { old, fresh, registration, save, remove } = device();
  remove.mockImplementation(async () => {
    expect(save).toHaveBeenCalledWith(fresh.toJSON());
  });
  expect(await enablePush("AQID", true)).toBe("on");
  expect(old.unsubscribe).toHaveBeenCalledOnce();
  expect(registration.update).toHaveBeenCalledOnce();
  expect(registration.pushManager.subscribe).toHaveBeenCalled();
  expect(remove).toHaveBeenCalledWith(old.endpoint);
});

test("failed renewal does not delete the server endpoint or report success", async () => {
  const { registration, remove } = device();
  registration.pushManager.subscribe.mockRejectedValue(
    new Error("subscription_failed"),
  );
  await expect(enablePush("AQID", true)).rejects.toThrow("subscription_failed");
  expect(remove).not.toHaveBeenCalled();
});

test("missing server keys never remove a working device subscription", async () => {
  const { old } = device();
  await expect(enablePush("", true)).rejects.toThrow("push_not_configured");
  expect(old.unsubscribe).not.toHaveBeenCalled();
});

test("local display test bypasses the server and uses the service worker", async () => {
  const { registration, save, remove } = device();
  await testLocalNotification();
  expect(registration.showNotification).toHaveBeenCalledWith(
    "Asistent Academie — test local",
    expect.objectContaining({
      body: expect.any(String),
      data: { url: "/settings" },
    }),
  );
  expect(save).not.toHaveBeenCalled();
  expect(remove).not.toHaveBeenCalled();
});
