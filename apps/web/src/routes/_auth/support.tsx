import { createFileRoute, redirect } from "@tanstack/react-router";
import { userQueryOptions } from "@apiQuery/query/auth";
import { HomeRoute, isStaffRole } from "@config/routes";
import { SupportInboxContainer } from "@pages/Support";

// The academy team's inbox: administrators and support members only.
export const Route = createFileRoute("/_auth/support")({
  validateSearch: (search: Record<string, unknown>) => ({
    chatId: typeof search.chatId === "string" ? search.chatId : undefined,
  }),
  beforeLoad: async ({ context: { queryClient } }) => {
    const user = await queryClient.ensureQueryData(userQueryOptions());
    if (!isStaffRole(user.role)) {
      throw redirect({
        to: HomeRoute,
        search: { chatId: undefined },
        replace: true,
      });
    }
  },
  component: SupportInboxContainer,
});
