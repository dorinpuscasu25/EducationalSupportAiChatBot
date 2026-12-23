import type { FC, ReactNode } from "react";

/** Title bar of a full-width screen (admin console, account settings). */
export const PageHeader: FC<{
  title: string;
  subtitle?: string;
  right?: ReactNode;
}> = ({ title, subtitle, right }) => (
  <div className="border-border flex flex-col gap-4 border-b px-4 py-5 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
    <div className="min-w-0">
      <h1 className="text-xl font-semibold wrap-anywhere">{title}</h1>
      {subtitle && (
        <p className="text-muted mt-1 text-sm wrap-anywhere">{subtitle}</p>
      )}
    </div>
    {right && <div className="min-w-0 shrink-0 sm:max-w-1/2">{right}</div>}
  </div>
);
