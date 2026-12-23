import { createFileRoute } from "@tanstack/react-router";
import { GuideContainer } from "@pages/Guide";

export const Route = createFileRoute("/_auth/guide")({
  component: GuideContainer,
});
