import type { FC } from "react";
import { Link } from "@tanstack/react-router";
import { Button } from "@components/core/Button";
import { Control } from "@components/core/Control";
import { Alert } from "@components/display/Alert";
import { AuthShell } from "@components/layout/AuthShell";
import { AuthRoutes } from "@config/routes";

export type LoginValues = { email: string; password: string };

type Props = {
  onSubmit: (values: LoginValues) => void;
  pending?: boolean;
  error?: string | null;
};

export const LoginPage: FC<Props> = ({ onSubmit, pending, error }) => {
  return (
    <AuthShell
      title="Autentificare"
      subtitle="Intră în contul tău de cursant."
      footer={
        <>
          Nu ai cont?{" "}
          <Link
            to={AuthRoutes.Register}
            className="text-accent hover:underline"
          >
            Creează unul
          </Link>
        </>
      }
    >
      <form
        id="login-form"
        method="post"
        autoComplete="on"
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (pending) return;
          // Password managers may fill the DOM without firing input/change.
          // Read the submitted controls directly and let the browser own them,
          // so a rerender cannot erase credentials supplied by AutoFill.
          const values = new FormData(event.currentTarget);
          onSubmit({
            email: String(values.get("email") ?? ""),
            password: String(values.get("password") ?? ""),
          });
        }}
      >
        <Alert>{error}</Alert>
        <label htmlFor="login-email" className="flex flex-col gap-1.5 text-sm">
          <span className="text-muted">Email</span>
          <Control.Input
            id="login-email"
            name="email"
            variant="compact"
            type="email"
            inputMode="email"
            autoComplete="username"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            required
          />
        </label>
        <label
          htmlFor="login-password"
          className="flex flex-col gap-1.5 text-sm"
        >
          <span className="text-muted">Parolă</span>
          <Control.Input
            id="login-password"
            name="password"
            type="password"
            variant="compact"
            autoComplete="current-password"
            required
          />
        </label>
        <div className="-mt-2 text-right">
          <Link
            to={AuthRoutes.Forgot}
            className="text-muted hover:text-primary text-xs"
          >
            Am uitat parola
          </Link>
        </div>
        <Button
          type="submit"
          variant="primary"
          loading={pending}
          className="w-full"
        >
          Intră în cont
        </Button>
      </form>
    </AuthShell>
  );
};
