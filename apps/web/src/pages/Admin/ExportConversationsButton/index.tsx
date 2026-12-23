import { useMutation } from "@tanstack/react-query";
import { LuDownload } from "react-icons/lu";
import { AdminApi } from "@api/admin";
import { Button } from "@components/core/Button";

/** Downloads conversations as one Markdown file; all users unless userId is set. */
export function ExportConversationsButton({ userId }: { userId?: string }) {
  const exportChats = useMutation({
    mutationFn: () => AdminApi.exportConversations(userId),
    onSuccess: (blob) => {
      const date = new Date().toISOString().slice(0, 10);
      const url = URL.createObjectURL(blob);
      const anchor = window.document.createElement("a");
      anchor.href = url;
      anchor.download = userId
        ? `conversatii-${userId.slice(0, 8)}-${date}.md`
        : `conversatii-${date}.md`;
      anchor.click();
      URL.revokeObjectURL(url);
    },
  });

  return (
    <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2 sm:flex-none">
      {exportChats.isError && (
        <span className="text-highlight text-xs wrap-anywhere">
          {exportChats.error.message}
        </span>
      )}
      <Button
        size="default"
        className="w-full gap-2 sm:w-auto"
        aria-label={
          exportChats.isPending ? "Se exportă…" : "Exportă conversațiile"
        }
        disabled={exportChats.isPending}
        onClick={() => exportChats.mutate()}
      >
        <LuDownload className="size-4" />
        <span className="sm:hidden">
          {exportChats.isPending ? "Se exportă…" : "Exportă"}
        </span>
        <span className="hidden sm:inline">
          {exportChats.isPending ? "Se exportă…" : "Exportă conversațiile"}
        </span>
      </Button>
    </div>
  );
}
