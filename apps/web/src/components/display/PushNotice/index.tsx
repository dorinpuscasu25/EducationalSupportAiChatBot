import type { FC } from "react";
import { LuBell, LuBellOff } from "react-icons/lu";
import type { PushState } from "@utils/push";
import { Button } from "@components/core/Button";

type Props = {
  state?: PushState;
  busy?: boolean;
  error?: string | null;
  onEnable?: () => void;
  onDisable?: () => void;
  /** Shorter copy, for a banner inside a conversation. */
  compact?: boolean;
};

const COPY: Record<PushState, string> = {
  on: "Notificările sunt active pe acest dispozitiv.",
  off: "Primește o notificare pe acest dispozitiv când echipa academiei îți scrie.",
  denied:
    "Notificările sunt blocate pentru acest site. Le poți permite din setările browserului (iconița de lângă adresă).",
  "needs-install":
    "Pe iPhone și iPad notificările merg doar din aplicația instalată: în Safari apasă Partajează → „Adaugă pe ecranul principal”, apoi deschide aplicația de pe ecran.",
  unsupported: "Acest browser nu poate primi notificări.",
};

/** Whether this device gets push notifications, and the button to change it. */
export const PushNotice: FC<Props> = ({
  state,
  busy,
  error,
  onEnable,
  onDisable,
  compact,
}) => {
  if (!state || (compact && (state === "on" || state === "unsupported"))) {
    return null;
  }
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="text-soft flex items-start gap-2 text-sm">
        {state === "on" ? (
          <LuBell className="mt-0.5 size-4 shrink-0" />
        ) : (
          <LuBellOff className="text-muted mt-0.5 size-4 shrink-0" />
        )}
        <div>
          <p>{COPY[state]}</p>
          {error && <p className="text-highlight mt-1 text-xs">{error}</p>}
        </div>
      </div>
      {state === "off" && onEnable && (
        <Button className="shrink-0" loading={busy} onClick={onEnable}>
          Activează notificările
        </Button>
      )}
      {state === "on" && onDisable && (
        <Button className="shrink-0" loading={busy} onClick={onDisable}>
          Dezactivează
        </Button>
      )}
    </div>
  );
};
