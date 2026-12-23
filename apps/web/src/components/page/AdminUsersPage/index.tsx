import { useMemo, useState, type FC, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import type { CreateUserPayload } from "@api/admin";
import type { UserListItem } from "@api/admin/response";
import type { UserRole, UserStatus } from "@api/auth/response";
import { Button } from "@components/core/Button";
import { Control } from "@components/core/Control";
import { Card } from "@components/display/Card";
import { ErrorState } from "@components/display/RouteState";
import { Table } from "@components/display/Table";
import { UserRoleBadge, UserStatusBadge } from "@components/display/UserBadges";
import { PageHeader } from "@components/layout/PageHeader";
import { AdminRoutes } from "@config/routes";
import { formatDate, formatNumber } from "@utils/format";
import { CreateUserForm } from "./CreateUserForm";

export type UsersFilter = UserStatus | "" | "admins";

const FILTERS: { key: UsersFilter; label: string }[] = [
  { key: "", label: "Toți" },
  { key: "pending", label: "În așteptare" },
  { key: "active", label: "Activi" },
  { key: "suspended", label: "Suspendați" },
  { key: "admins", label: "Administratori" },
];

const PAGE_SIZE = 15;

type Props = {
  users?: UserListItem[];
  headerActions?: ReactNode;
  loading?: boolean;
  /** The list could not load (C3): shown in place of the table. */
  loadFailure?: { message: string; onRetry: () => void };
  /** Status filter ("" lists everyone, "admins" only administrators). */
  status: UsersFilter;
  onStatusChange: (status: UsersFilter) => void;
  /** Make a user an administrator, or back a regular user. */
  onSetRole?: (userId: string, role: UserRole) => void;
  /** The user whose role change is in flight. */
  roleChanging?: string;
  onOpenUser: (userId: string) => void;
  onCreateUser: (payload: CreateUserPayload) => Promise<unknown>;
  /** The create form opened or closed: its last outcome no longer applies. */
  onCreateToggle: () => void;
  createError?: string | null;
};

export const AdminUsersPage: FC<Props> = ({
  users,
  headerActions,
  loading,
  loadFailure,
  status,
  onStatusChange,
  onOpenUser,
  onSetRole,
  roleChanging,
  onCreateUser,
  onCreateToggle,
  createError,
}) => {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [showCreate, setShowCreate] = useState(false);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = (users ?? []).filter(
      (u) => status !== "admins" || u.role === "admin",
    );
    if (!q) return list;
    return list.filter((u) =>
      `${u.first_name} ${u.last_name} ${u.email}`.toLowerCase().includes(q),
    );
  }, [users, search, status]);

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, pageCount - 1);
  const rows = filtered.slice(
    safePage * PAGE_SIZE,
    safePage * PAGE_SIZE + PAGE_SIZE,
  );

  return (
    <>
      <PageHeader
        title="Utilizatori"
        subtitle={
          loadFailure ? undefined : `${formatNumber(filtered.length)} rezultate`
        }
        right={
          <div className="flex flex-wrap items-center gap-2">
            {headerActions}
            <Button
              aria-label={showCreate ? "Închide" : "+ Adaugă utilizator"}
              className="flex-1 sm:flex-none"
              onClick={() => {
                setShowCreate((v) => !v);
                onCreateToggle();
              }}
            >
              <span className="sm:hidden">
                {showCreate ? "Închide" : "+ Adaugă"}
              </span>
              <span className="hidden sm:inline">
                {showCreate ? "Închide" : "+ Adaugă utilizator"}
              </span>
            </Button>
          </div>
        }
      />
      <div className="p-4 sm:p-6 lg:p-8">
        {showCreate && (
          <CreateUserForm
            onSubmit={onCreateUser}
            onDone={() => setShowCreate(false)}
            error={createError}
          />
        )}
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <Control.Select
            variant="compact"
            aria-label="Filtrează utilizatorii"
            className="sm:hidden"
            value={status}
            options={FILTERS.map(({ key, label }) => ({ value: key, label }))}
            onChange={(event) => {
              onStatusChange(event.target.value as UsersFilter);
              setPage(0);
            }}
          />
          <div className="hidden flex-wrap gap-1 sm:flex">
            {FILTERS.map((f) => (
              <button
                key={f.key || "all"}
                onClick={() => {
                  onStatusChange(f.key);
                  setPage(0);
                }}
                className={
                  "min-h-11 shrink-0 rounded-lg px-3 py-2 text-sm whitespace-nowrap transition-colors " +
                  (status === f.key
                    ? "bg-pop/60 text-primary"
                    : "text-muted hover:bg-pop/30")
                }
              >
                {f.label}
              </button>
            ))}
          </div>
          <Control.Input
            variant="compact"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(0);
            }}
            aria-label="Caută după nume sau email"
            placeholder="Caută după nume sau email…"
            className="w-full sm:max-w-72"
          />
        </div>

        {loadFailure ? (
          <ErrorState {...loadFailure} />
        ) : (
          <>
            <Card theme="subtle" spacing="none" className="overflow-hidden">
              <Table.Root>
                <Table.Head
                  columns={[
                    "Utilizator",
                    "Rol",
                    "Status",
                    "Pachet",
                    "Sesiuni",
                    "Consum lună",
                    "",
                  ]}
                />
                <Table.Body>
                  {loading && (
                    <Table.Message colSpan={7}>Se încarcă…</Table.Message>
                  )}
                  {!loading && rows.length === 0 && (
                    <Table.Message colSpan={7}>
                      Niciun utilizator.
                    </Table.Message>
                  )}
                  {rows.map((u) => (
                    <UserRow
                      key={u.id}
                      user={u}
                      onClick={() => onOpenUser(u.id)}
                      onSetRole={onSetRole}
                      roleChanging={roleChanging === u.id}
                    />
                  ))}
                </Table.Body>
              </Table.Root>
            </Card>

            {pageCount > 1 && (
              <div className="mt-4 flex items-center justify-between gap-3 text-sm sm:justify-end">
                <button
                  disabled={safePage === 0}
                  onClick={() => setPage(safePage - 1)}
                  className="text-muted hover:text-primary min-h-11 px-2 disabled:opacity-40"
                >
                  ← Anterior
                </button>
                <span className="text-muted">
                  {safePage + 1} / {pageCount}
                </span>
                <button
                  disabled={safePage >= pageCount - 1}
                  onClick={() => setPage(safePage + 1)}
                  className="text-muted hover:text-primary min-h-11 px-2 disabled:opacity-40"
                >
                  Următor →
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </>
  );
};

const UserRow: FC<{
  user: UserListItem;
  onClick: () => void;
  onSetRole?: (userId: string, role: UserRole) => void;
  roleChanging?: boolean;
}> = ({ user, onClick, onSetRole, roleChanging }) => {
  const isAdmin = user.role === "admin";
  const limit = user.quota?.monthly_token_limit ?? 0;
  const used = user.quota?.tokens_used ?? 0;
  return (
    <tr
      onClick={onClick}
      className="hover:bg-pop/30 cursor-pointer transition-colors"
    >
      <td className="px-5 py-3">
        {/* The row's way in for the keyboard (C8); a click anywhere else on
            the row opens the same page. */}
        <Link
          to={AdminRoutes.UserDetail}
          params={{ userId: user.id }}
          onClick={(event) => event.stopPropagation()}
          className="block min-h-11 rounded-sm wrap-anywhere"
        >
          <span className="block font-medium">
            {user.first_name} {user.last_name}
          </span>
          <span className="text-muted mt-1 block text-xs wrap-anywhere">
            {user.email}
          </span>
        </Link>
      </td>
      <td data-label="Rol" className="px-5 py-3">
        <UserRoleBadge role={user.role} />
      </td>
      <td data-label="Status" className="px-5 py-3">
        <UserStatusBadge status={user.status} />
      </td>
      <td data-label="Pachet" className="px-5 py-3">
        {user.quota?.package_name || <span className="text-muted">—</span>}
      </td>
      <td data-label="Sesiuni" className="px-5 py-3">
        {user.session_count > 0 ? (
          <>
            <div className="font-medium">{user.session_count}</div>
            {user.last_active_at && (
              <div className="text-muted text-xs">
                ultima: {formatDate(user.last_active_at)}
              </div>
            )}
          </>
        ) : (
          <span className="text-muted">—</span>
        )}
      </td>
      <td data-label="Consum lunar" className="px-5 py-3 text-xs">
        {limit
          ? `${formatNumber(used)} / ${formatNumber(limit)}`
          : used
            ? `${formatNumber(used)} / ∞`
            : "—"}
      </td>
      <td data-label="Acțiuni" className="px-5 py-3 text-right">
        {onSetRole && (
          <Button
            variant="ghost"
            className="px-2.5 py-1 text-xs whitespace-nowrap"
            disabled={roleChanging}
            aria-label={
              isAdmin
                ? `Scoate rolul admin pentru ${user.email}`
                : `Fă admin pe ${user.email}`
            }
            onClick={(event) => {
              event.stopPropagation();
              const question = isAdmin
                ? `Scoți rolul de administrator pentru ${user.email}?`
                : `Faci administrator pe ${user.email}? Va avea acces la tot panoul de admin.`;
              if (window.confirm(question)) {
                onSetRole(user.id, isAdmin ? "user" : "admin");
              }
            }}
          >
            {isAdmin ? "Scoate admin" : "Fă admin"}
          </Button>
        )}
      </td>
    </tr>
  );
};
