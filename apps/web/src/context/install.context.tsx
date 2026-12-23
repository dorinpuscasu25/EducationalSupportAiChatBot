import { createContext, use, useEffect, useState, type ReactNode } from "react";
import { isIos, isStandalone } from "@utils/push";

interface InstallPromptEvent extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

function useInstallState() {
  const [prompt, setPrompt] = useState<InstallPromptEvent | null>(null);
  const [installed, setInstalled] = useState(isStandalone);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const capture = (event: Event) => {
      event.preventDefault();
      setPrompt(event as InstallPromptEvent);
    };
    const complete = () => {
      setInstalled(true);
      setPrompt(null);
    };
    const displayMode = window.matchMedia("(display-mode: standalone)");
    const updateDisplayMode = () => setInstalled(isStandalone());
    window.addEventListener("beforeinstallprompt", capture);
    window.addEventListener("appinstalled", complete);
    displayMode.addEventListener("change", updateDisplayMode);
    return () => {
      window.removeEventListener("beforeinstallprompt", capture);
      window.removeEventListener("appinstalled", complete);
      displayMode.removeEventListener("change", updateDisplayMode);
    };
  }, []);

  return {
    installed,
    ios: isIos(),
    mobile: isIos() || /Android/i.test(navigator.userAgent),
    secure: window.isSecureContext,
    canPrompt: Boolean(prompt),
    busy,
    error,
    install: async () => {
      if (!prompt || busy) return;
      setBusy(true);
      setError(null);
      // The browser allows each captured prompt to be used only once.
      setPrompt(null);
      try {
        await prompt.prompt();
        const { outcome } = await prompt.userChoice;
        if (outcome === "accepted") setInstalled(true);
      } catch {
        setError(
          "Instalarea nu a pornit. Folosește meniul browserului sau încearcă din nou după reîncărcarea paginii.",
        );
      } finally {
        setBusy(false);
      }
    },
  };
}

const InstallContext = createContext<ReturnType<typeof useInstallState> | null>(
  null,
);

export function InstallProvider({ children }: { children: ReactNode }) {
  const state = useInstallState();
  return <InstallContext value={state}>{children}</InstallContext>;
}

export function useInstall() {
  const state = use(InstallContext);
  if (!state) throw new Error("useInstall requires InstallProvider");
  return state;
}
