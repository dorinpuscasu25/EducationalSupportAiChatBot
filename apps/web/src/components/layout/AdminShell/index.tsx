import { useEffect, useRef, useState, type FC, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import {
  LuLayoutDashboard,
  LuUsers,
  LuArrowLeft,
  LuLibrary,
  LuSettings,
  LuGraduationCap,
  LuHeadset,
  LuMenu,
  LuX,
} from "react-icons/lu";
import { AdminRoutes, HomeRoute, SupportRoutes } from "@config/routes";

const NAV = [
  {
    to: AdminRoutes.Overview,
    label: "Prezentare",
    icon: LuLayoutDashboard,
    exact: true,
  },
  { to: AdminRoutes.Users, label: "Utilizatori", icon: LuUsers, exact: false },
  {
    to: AdminRoutes.Knowledge,
    label: "Documente",
    icon: LuLibrary,
    exact: false,
  },
  {
    to: AdminRoutes.Settings,
    label: "Setări",
    icon: LuSettings,
    exact: false,
  },
] as const;

const Navigation: FC<{ onNavigate?: () => void }> = ({ onNavigate }) => (
  <>
    <div className="border-border flex items-center gap-2 border-b px-5 py-4">
      <div className="bg-dim/20 text-highlight flex size-7 items-center justify-center rounded-md">
        <LuGraduationCap className="size-4" />
      </div>
      <div className="font-semibold">Admin</div>
    </div>

    <nav aria-label="Administrare" className="flex flex-1 flex-col gap-1 p-3">
      {NAV.map(({ to, label, icon: Icon, exact }) => (
        <Link
          key={to}
          to={to}
          activeOptions={{ exact }}
          onClick={onNavigate}
          className="text-muted hover:bg-pop/40 flex min-h-12 items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors"
          activeProps={{
            className: "bg-pop/60 text-primary",
          }}
        >
          <Icon className="size-4" />
          {label}
        </Link>
      ))}
      <Link
        to={SupportRoutes.Inbox}
        search={{ chatId: undefined }}
        onClick={onNavigate}
        className="text-muted hover:bg-pop/40 flex min-h-12 items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors"
      >
        <LuHeadset className="size-4" />
        Inbox echipă
      </Link>
    </nav>

    <div className="border-border border-t p-3">
      <Link
        to={HomeRoute}
        search={{ chatId: undefined }}
        onClick={onNavigate}
        className="text-muted hover:text-primary flex min-h-12 items-center gap-2 px-3 py-2 text-sm"
      >
        <LuArrowLeft className="size-4" />
        Înapoi la platformă
      </Link>
    </div>
  </>
);

export const AdminShell: FC<{ children: ReactNode }> = ({ children }) => {
  const drawer = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const close = () => drawer.current?.close();

  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 1024px)");
    const onResize = () => {
      if (desktop.matches) drawer.current?.close();
    };
    desktop.addEventListener("change", onResize);
    return () => desktop.removeEventListener("change", onResize);
  }, []);

  return (
    <div className="bg-background/40 text-primary flex h-full min-h-0 min-w-0 flex-col overflow-hidden lg:flex-row">
      <header className="border-border bg-background flex shrink-0 items-center justify-between gap-3 border-b px-4 py-3 lg:hidden">
        <div className="flex items-center gap-2.5 font-semibold">
          <LuGraduationCap className="size-5" /> Administrare
        </div>
        <button
          type="button"
          aria-label="Deschide meniul de administrare"
          aria-expanded={open}
          aria-controls="admin-mobile-menu"
          className="border-border bg-pop flex size-11 items-center justify-center rounded-xl border"
          onClick={() => {
            drawer.current?.showModal();
            setOpen(true);
          }}
        >
          <LuMenu className="size-5" />
        </button>
      </header>
      <aside className="border-border bg-pop/20 hidden w-60 shrink-0 flex-col border-r lg:flex">
        <Navigation />
      </aside>
      <dialog
        ref={drawer}
        id="admin-mobile-menu"
        aria-label="Meniu de administrare"
        className="admin-drawer border-border bg-background text-primary border-r p-0 backdrop:bg-black/70"
        onClose={() => setOpen(false)}
        onClick={(event) => {
          if (event.target === event.currentTarget) close();
        }}
      >
        <div className="flex min-h-full flex-col">
          <div className="flex justify-end px-4 pt-3">
            <button
              type="button"
              aria-label="Închide meniul de administrare"
              className="text-muted hover:bg-pop hover:text-primary flex size-11 items-center justify-center rounded-xl"
              onClick={close}
            >
              <LuX className="size-5" />
            </button>
          </div>
          <Navigation onNavigate={close} />
        </div>
      </dialog>
      <main className="min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain">
        {children}
      </main>
    </div>
  );
};
