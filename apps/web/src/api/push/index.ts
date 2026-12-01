import { HTTP } from "@api/http";

export type PushConfig = {
  /** Whether the server has VAPID keys (web push is set up). */
  enabled: boolean;
  public_key: string;
  /** Whether this user has at least one device subscribed. */
  subscribed: boolean;
};

// The user's devices for web push notifications (see utils/push.ts).
export const PushApi = {
  config() {
    return HTTP.get<PushConfig>("/push/config");
  },
  subscribe(subscription: PushSubscriptionJSON) {
    return HTTP.post<void>("/push/subscriptions", subscription);
  },
  unsubscribe(endpoint: string) {
    return HTTP.request<void>("DELETE", "/push/subscriptions", {
      data: { endpoint },
    });
  },
};
