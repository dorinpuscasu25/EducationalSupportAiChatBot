import { useNavigate } from "@tanstack/react-router";
import { useUser } from "@apiQuery/query/auth";
import { GuidePage } from "@components/page/GuidePage";
import { HomeRoute, isStaffRole } from "@config/routes";

export const GuideContainer = () => {
  const user = useUser();
  const navigate = useNavigate();
  return (
    <GuidePage
      isStaff={isStaffRole(user.role)}
      onBack={() => navigate({ to: HomeRoute, search: { chatId: undefined } })}
    />
  );
};
