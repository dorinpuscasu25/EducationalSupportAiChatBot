import { useId, useState } from "react";
import { LuDownload, LuX } from "react-icons/lu";
import { Button } from "@components/core/Button";
import { APP_NAME } from "@config/brand";
import { useInstall } from "@context/install.context";

/** Always available in Settings; promoted on mobile from the first visit. */
export function InstallApp({ banner = false }: { banner?: boolean }) {
  const install = useInstall();
  const [dismissed, setDismissed] = useState(false);
  const [instructions, setInstructions] = useState(false);
  const instructionsId = useId();

  if (
    banner &&
    (dismissed || install.installed || (!install.mobile && !install.canPrompt))
  )
    return null;
  if (install.installed)
    return (
      <p className="text-soft text-sm">
        Aplicația este instalată pe acest dispozitiv. Poți activa notificările
        mai jos.
      </p>
    );

  return (
    <section
      aria-label="Instalare aplicație"
      className={
        banner
          ? "border-border bg-overlay max-h-[45dvh] shrink-0 overflow-y-auto border-b px-4 py-3"
          : "text-sm"
      }
    >
      <div className="mx-auto flex max-w-5xl items-start gap-3">
        <LuDownload className="text-secondary mt-1 size-5 shrink-0" />
        <div className="min-w-0 flex-1">
          <p className="text-primary text-sm font-medium">
            Instalează {APP_NAME}
          </p>
          <p className="text-muted mt-1 text-xs">
            Deschide aplicația direct de pe ecranul principal, apoi activează
            notificările din Setări.
          </p>
          {!install.secure ? (
            <p className="text-soft mt-2 text-sm">
              Deschide platforma la adresa HTTPS pentru instalare și notificări.
            </p>
          ) : (
            <Button
              className="mt-3 text-sm"
              loading={install.busy}
              aria-expanded={install.canPrompt ? undefined : instructions}
              aria-controls={install.canPrompt ? undefined : instructionsId}
              onClick={() =>
                install.canPrompt
                  ? void install.install()
                  : setInstructions(!instructions)
              }
            >
              {install.canPrompt
                ? "Instalează aplicația"
                : "Cum instalez aplicația?"}
            </Button>
          )}
          {instructions && install.secure && (
            <div
              id={instructionsId}
              className="text-soft mt-3 space-y-2 text-sm"
            >
              {install.ios ? (
                <>
                  <p>Deschide această adresă în Safari.</p>
                  <ol className="list-decimal space-y-1 pl-5">
                    <li>Apasă Partajează (pătratul cu săgeata în sus).</li>
                    <li>Alege „Adaugă pe ecranul principal”, apoi „Adaugă”.</li>
                    <li>Deschide aplicația de pe ecranul principal.</li>
                    <li>
                      În Setări → Notificări apasă „Activează notificările” și
                      permite-le. Ai nevoie de iOS / iPadOS 16.4 sau mai nou.
                    </li>
                  </ol>
                </>
              ) : (
                <p>
                  În Chrome sau Edge deschide meniul ⋮ → „Instalează aplicația”
                  sau „Adaugă pe ecranul principal”. Dacă ai deschis linkul din
                  altă aplicație, deschide-l mai întâi în browser. După
                  instalare, deschide aplicația și activează notificările din
                  Setări.
                </p>
              )}
            </div>
          )}
          {install.error && (
            <p role="alert" className="text-highlight mt-2 text-sm">
              {install.error}
            </p>
          )}
        </div>
        {banner && (
          <button
            type="button"
            aria-label="Închide invitația de instalare"
            className="text-muted hover:text-primary rounded-md p-2"
            onClick={() => setDismissed(true)}
          >
            <LuX className="size-5" />
          </button>
        )}
      </div>
    </section>
  );
}
