import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { PushApi } from "@api/push";
import { keys } from "@apiQuery/keys";
import {
  disablePush,
  enablePush,
  pushState,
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

  useEffect(() => {
    if (!config.data) return;
    let current = true;
    pushState(config.data.enabled)
      .then((next) => current && setState(next))
      .catch(() => current && setState("unsupported"));
    return () => {
      current = false;
    };
  }, [config.data]);

  const run = async (action: () => Promise<PushState>) => {
    setBusy(true);
    setError(null);
    try {
      setState(await action());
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
    enable: () => run(() => enablePush(config.data?.public_key ?? "")),
    disable: () =>
      run(async () => {
        await disablePush();
        return "off";
      }),
  };
}
