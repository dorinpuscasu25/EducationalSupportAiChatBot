import type { FC } from "react";
import { LuShield, LuSettings, LuLogOut, LuHeadset } from "react-icons/lu";
import { Link } from "@components/core/Link";
import { Avatar } from "@components/display/Avatar";
import { AccountRoutes, AdminRoutes, SupportRoutes } from "@config/routes";

export const UserFooter: FC<{
  name: string;
  email: string;
  initials: string;
  avatarUrl?: string;
  isAdmin: boolean;
  /** Admins and support members open the team inbox from here. */
  isStaff?: boolean;
  onLogout: () => void;
}> = ({ name, email, initials, avatarUrl, isAdmin, isStaff, onLogout }) => (
  <div className="flex flex-col gap-2">
    {isStaff && (
      <Link
        to={SupportRoutes.Inbox}
        search={{ chatId: undefined }}
        className="text-muted hover:text-primary flex min-h-11 items-center gap-2 text-sm"
      >
        <LuHeadset className="size-4" />
        Inbox echipă
      </Link>
    )}
    {isAdmin && (
      <Link
        to={AdminRoutes.Overview}
        className="text-muted hover:text-primary flex min-h-11 items-center gap-2 text-sm"
      >
        <LuShield className="size-4" />
        Admin
      </Link>
    )}
    <div className="flex items-center gap-2">
      <Avatar src={avatarUrl} initials={initials} />
      <div className="min-w-0 flex-1">
        <div className="text-primary truncate text-sm">{name}</div>
        <div className="text-muted truncate text-xs">{email}</div>
      </div>
      <Link
        to={AccountRoutes.Settings}
        className="text-muted hover:text-primary flex size-11 shrink-0 items-center justify-center rounded-lg"
        aria-label="Setări cont"
      >
        <LuSettings className="size-4" />
      </Link>
      <button
        onClick={onLogout}
        className="text-muted hover:text-primary flex size-11 shrink-0 items-center justify-center rounded-lg"
        title="Deconectare"
      >
        <LuLogOut className="size-4" />
      </button>
    </div>
  </div>
);
