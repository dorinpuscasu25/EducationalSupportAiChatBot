import { Outlet, createRootRouteWithContext } from "@tanstack/react-router";
import type { QueryClient } from "@tanstack/react-query";
import { InstallProvider } from "@context/install.context";
import { InstallApp } from "@components/display/InstallApp";

interface MyRouterContext {
  queryClient: QueryClient;
}

export const Route = createRootRouteWithContext<MyRouterContext>()({
  component: RootComponent,
});

function RootComponent() {
  return (
    <InstallProvider>
      <div className="app-viewport flex flex-col">
        <InstallApp banner />
        <div className="relative min-h-0 flex-1 overflow-y-auto">
          <Outlet />
        </div>
      </div>
    </InstallProvider>
  );
}
