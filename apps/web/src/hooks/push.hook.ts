import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { PushApi } from "@api/push";
import { keys } from "@apiQuery/keys";
import {
  disablePush,
  enablePush,
  pushState,
  testLocalNotification,
  type PushState,
} from "@utils/push";

/** This device's push notifications: state, and turning them on or off. */
export function usePushNotifications() {
  const config = useQuery({
    queryKey: keys.push.config(),
    queryFn: () => PushApi.config(),
    staleTime: 5 * 60_000,
  });
  const [state, setState] = useState<PushState>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!config.data || busy) return;
    let current = true;
    const check = () => {
      if (document.visibilityState === "hidden") return;
      void pushState(config.data.enabled)
        .then((next) => current && setState(next))
        .catch(() => current && setState("sync-error"));
    };
    check();
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      current = false;
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, [config.data, busy]);

  const run = async (
    action: () => Promise<PushState>,
    successNotice?: string | ((next: PushState) => string | null),
  ) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const next = await action();
      setState(next);
      setNotice(
        typeof successNotice === "function"
          ? successNotice(next)
          : (successNotice ?? null),
      );
    } catch {
      setError("Nu am putut schimba notificările. Încearcă din nou.");
    } finally {
      setBusy(false);
    }
  };

  return {
    state,
    busy,
    error,
    notice,
    repair: () =>
      run(
        () => enablePush(config.data?.public_key ?? "", true),
        (next) =>
          next === "on"
            ? "Telefonul a fost reînregistrat pentru notificări."
            : null,
      ),
    testLocal: () =>
      run(async () => {
        await testLocalNotification();
        return state ?? "sync-error";
      }, "Testul local a fost lansat. Dacă nu apare, verifică notificările aplicației și modul Concentrare din setările telefonului."),
    enable: () => run(() => enablePush(config.data?.public_key ?? "")),
    disable: () =>
      run(async () => {
        await disablePush();
        return "off";
      }),
  };
}
