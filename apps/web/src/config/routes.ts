// Every navigable path lives here; routes, links and navigate() calls use these
// constants instead of string literals.

export const AuthRoutes = {
  Login: "/login",
  Register: "/register",
  Verify: "/verify",
  Forgot: "/forgot",
  Reset: "/reset",
} as const;

export const SessionsRoutes = {
  Sessions: "/sessions",
} as const;

export const AccountRoutes = {
  Settings: "/settings",
  /** What the assistant can and cannot do. */
  Guide: "/guide",
} as const;

export const AdminRoutes = {
  Overview: "/admin",
  Users: "/admin/users",
  UserDetail: "/admin/users/$userId",
  Knowledge: "/admin/knowledge",
  Settings: "/admin/settings",
} as const;

/** The academy team's inbox: conversations that need a person. */
export const SupportRoutes = {
  Inbox: "/support",
} as const;

/** Who may open the team inbox. */
export const isStaffRole = (role?: string) =>
  role === "admin" || role === "support";

/** Where signed-in users land by default. */
export const HomeRoute = SessionsRoutes.Sessions;
