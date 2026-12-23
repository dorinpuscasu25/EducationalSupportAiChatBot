import type { FC, ReactNode } from "react";
import { LuHeadset, LuUserRound } from "react-icons/lu";
import type { ChatStatus, EscalationReason } from "@api/chats/response";
import { Button } from "@components/core/Button";

/** The student's way to reach a person, in the conversation header. */
export const RequestTeamButton: FC<{
  onRequest: () => void;
  pending?: boolean;
}> = ({ onRequest, pending }) => (
  <Button
    className="h-9 shrink-0 gap-2 px-3 text-sm"
    loading={pending}
    onClick={onRequest}
  >
    <LuHeadset className="size-4" />
    Vorbește cu echipa
  </Button>
);

/**
 * What the student should know while the team is involved: that they asked
 * for help, or who they are talking with. `children` is the push notice.
 */
export const TeamStatus: FC<{
  status?: ChatStatus;
  reason?: EscalationReason;
  agentName?: string;
  error?: string | null;
  children?: ReactNode;
}> = ({ status, reason, agentName, error, children }) => {
  if (status !== "waiting" && status !== "human") {
    return error ? (
      <p role="alert" className="text-highlight mb-4 text-sm">
        {error}
      </p>
    ) : null;
  }
  return (
    <div
      role="status"
      className="border-border bg-pop/30 mb-5 flex flex-col gap-3 rounded-xl border p-4"
    >
      <div className="text-soft flex items-start gap-2 text-sm">
        {status === "human" ? (
          <>
            <LuUserRound className="mt-0.5 size-4 shrink-0" />
            <p>
              Vorbești acum cu{" "}
              <span className="text-primary font-medium">
                {agentName || "un coleg"}
              </span>{" "}
              din echipa academiei. Asistentul AI revine când colegul se
              deconectează.
            </p>
          </>
        ) : (
          <>
            <LuHeadset className="mt-0.5 size-4 shrink-0" />
            {reason === "review" ? (
              <p>
                Echipa verifică răspunsul înainte să ți-l trimită. Apare aici
                imediat ce este gata.
              </p>
            ) : (
              <p>
                Ai cerut ajutorul echipei academiei. Un coleg va intra în
                această conversație cât mai curând. Între timp, asistentul îți
                răspunde în continuare.
              </p>
            )}
          </>
        )}
      </div>
      {children}
    </div>
  );
};
