import { useEffect, useRef, useState, type FC, type ReactNode } from "react";
import {
  LuArrowLeft,
  LuHeadset,
  LuLogIn,
  LuLogOut,
  LuSearch,
  LuSend,
} from "react-icons/lu";
import { twJoin } from "tailwind-merge";
import type {
  InboxFilter,
  InboxItem,
  InboxSummary,
  SupportConversation,
} from "@api/support/response";
import type { MessageRole } from "@api/chats/response";
import { Button } from "@components/core/Button";
import { Control } from "@components/core/Control";
import { Alert } from "@components/display/Alert";
import { Badge } from "@components/display/Badge";
import { MessageItem } from "@components/display/Chat";
import { formatDateTime } from "@utils/format";

const FILTERS: { key: InboxFilter; label: string }[] = [
  { key: "waiting", label: "Așteaptă" },
  { key: "mine", label: "Ale mele" },
  { key: "active", label: "Cu echipa" },
  { key: "all", label: "Toate" },
];

const studentName = (s: { first_name: string; last_name: string }) =>
  `${s.first_name} ${s.last_name}`.trim() || "Cursant";

const AUTHOR: Record<MessageRole, string> = {
  user: "Cursant",
  assistant: "AI",
  agent: "Echipa",
  system: "",
};

/** Who is answering this conversation, in a word or two. */
const StatusBadge: FC<{
  status: string;
  agentName?: string;
  mine: boolean;
}> = ({ status, agentName, mine }) =>
  status === "waiting" ? (
    <Badge variant="pill">Așteaptă echipa</Badge>
  ) : status === "human" ? (
    <Badge variant="outline">{mine ? "Tu" : agentName || "Echipa"}</Badge>
  ) : (
    <span className="text-muted text-xs">Asistent AI</span>
  );

type Props = {
  /** Links back to the platform and, for admins, to the admin panel. */
  nav: ReactNode;
  filter: InboxFilter;
  onFilter: (filter: InboxFilter) => void;
  search: string;
  onSearch: (q: string) => void;
  summary?: InboxSummary;
  items?: InboxItem[];
  itemsLoading?: boolean;
  itemsError?: string | null;
  selectedId?: string;
  onSelect: (chatId?: string) => void;
  conversation?: SupportConversation;
  conversationLoading?: boolean;
  conversationError?: string | null;
  loadAttachment: (attachmentId: string) => Promise<Blob>;
  onJoin: () => void;
  onLeave: () => void;
  /** Resolves once the message is saved; the composer then clears. */
  onSend: (content: string) => Promise<unknown>;
  joinPending?: boolean;
  leavePending?: boolean;
  sendPending?: boolean;
  actionError?: string | null;
  /** This device's push notifications (see PushNotice). */
  pushNotice?: ReactNode;
};

export const SupportInboxPage: FC<Props> = (props) => {
  const { selectedId } = props;
  return (
    <div className="bg-background/40 text-primary flex h-dvh">
      <aside
        className={twJoin(
          "border-border bg-pop/20 w-full flex-col border-r md:flex md:w-96 md:shrink-0",
          selectedId ? "hidden" : "flex",
        )}
      >
        <InboxList {...props} />
      </aside>
      <main
        className={twJoin(
          "min-w-0 flex-1 flex-col",
          selectedId ? "flex" : "hidden md:flex",
        )}
      >
        {selectedId ? (
          <ConversationPane {...props} />
        ) : (
          <div className="flex flex-1 flex-col items-center justify-center gap-6 p-8 text-center">
            <LuHeadset className="text-muted size-10" />
            <div>
              <h2 className="text-lg font-semibold">Inbox echipă</h2>
              <p className="text-muted mt-1 max-w-md text-sm">
                Aici apar cursanții care au cerut ajutorul echipei sau la care
                asistentul nu a știut să răspundă. Alege o conversație din
                stânga.
              </p>
            </div>
            {props.pushNotice && (
              <div className="border-border bg-pop/30 w-full max-w-xl rounded-xl border p-4 text-left">
                {props.pushNotice}
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );
};

const InboxList: FC<Props> = ({
  nav,
  filter,
  onFilter,
  search,
  onSearch,
  summary,
  items,
  itemsLoading,
  itemsError,
  selectedId,
  onSelect,
}) => (
  <>
    <div className="border-border border-b px-4 py-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h1 className="flex items-center gap-2 font-semibold">
          <LuHeadset className="size-4" /> Inbox echipă
        </h1>
        {nav}
      </div>
      <div role="tablist" className="mb-3 flex flex-wrap gap-1">
        {FILTERS.map(({ key, label }) => {
          const count =
            key === "waiting"
              ? summary?.waiting
              : key === "mine"
                ? summary?.mine
                : undefined;
          return (
            <button
              key={key}
              role="tab"
              aria-selected={filter === key}
              onClick={() => onFilter(key)}
              className={twJoin(
                "rounded-lg px-2.5 py-1.5 text-xs transition-colors",
                filter === key
                  ? "bg-pop/70 text-primary"
                  : "text-muted hover:bg-pop/40",
              )}
            >
              {label}
              {count ? ` · ${count}` : ""}
            </button>
          );
        })}
      </div>
      <label className="relative block">
        <LuSearch className="text-muted pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
        <Control.Input
          variant="compact"
          className="pl-9"
          placeholder="Caută cursant sau conversație"
          value={search}
          onChange={(event) => onSearch(event.target.value)}
        />
      </label>
    </div>
    <div className="flex-1 overflow-y-auto">
      {itemsError ? (
        <Alert className="m-4">{itemsError}</Alert>
      ) : itemsLoading && !items ? (
        <p className="text-muted p-4 text-sm">Se încarcă…</p>
      ) : !items?.length ? (
        <p className="text-muted p-4 text-sm">
          {filter === "waiting"
            ? "Nicio cerere în așteptare."
            : "Nicio conversație."}
        </p>
      ) : (
        <ul>
          {items.map((item) => (
            <li key={item.id}>
              <button
                onClick={() => onSelect(item.id)}
                aria-current={item.id === selectedId}
                className={twJoin(
                  "border-border w-full border-b px-4 py-3 text-left transition-colors",
                  item.id === selectedId ? "bg-pop/60" : "hover:bg-pop/30",
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm font-medium">
                    {studentName(item.student)}
                  </span>
                  <StatusBadge
                    status={item.status}
                    agentName={item.agent_name}
                    mine={item.mine}
                  />
                </div>
                <div className="text-muted mt-0.5 truncate text-xs">
                  {item.title || "Conversație"}
                </div>
                {item.last_message && (
                  <div className="text-soft mt-1 line-clamp-2 text-xs">
                    {AUTHOR[item.last_message.role] &&
                      `${AUTHOR[item.last_message.role]}: `}
                    {item.last_message.content}
                  </div>
                )}
                <div className="text-dim mt-1 text-[11px]">
                  {item.status === "waiting" && item.escalated_at
                    ? `Cerere ${formatDateTime(item.escalated_at)}${
                        item.escalation_reason === "assistant"
                          ? " · AI nu a știut"
                          : ""
                      }`
                    : formatDateTime(item.updated_at)}
                </div>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  </>
);

const ConversationPane: FC<Props> = ({
  conversation,
  conversationLoading,
  conversationError,
  onSelect,
  loadAttachment,
  onJoin,
  onLeave,
  onSend,
  joinPending,
  leavePending,
  sendPending,
  actionError,
}) => {
  const bottomRef = useRef<HTMLDivElement>(null);
  const [draft, setDraft] = useState("");
  const count = conversation?.messages?.length ?? 0;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [count]);

  const send = () => {
    const content = draft.trim();
    if (!content || sendPending) return;
    onSend(content).then(
      () => setDraft(""),
      () => undefined,
    );
  };

  const header = (
    <button
      onClick={() => onSelect(undefined)}
      className="text-muted hover:text-primary flex items-center gap-1 text-sm md:hidden"
    >
      <LuArrowLeft className="size-4" /> Inbox
    </button>
  );

  if (conversationError) {
    return (
      <div className="p-6">
        {header}
        <Alert className="mt-4">{conversationError}</Alert>
      </div>
    );
  }
  if (!conversation) {
    return (
      <div className="p-6">
        {header}
        <p className="text-muted mt-4 text-sm">
          {conversationLoading ? "Se încarcă…" : "Conversația nu există."}
        </p>
      </div>
    );
  }

  const { status, mine, student } = conversation;
  return (
    <>
      <div className="border-border flex flex-wrap items-start justify-between gap-3 border-b px-6 py-4">
        <div className="min-w-0">
          {header}
          <h2 className="truncate font-semibold">{studentName(student)}</h2>
          <p className="text-muted truncate text-xs">
            {student.email} · {conversation.title || "Conversație"}
          </p>
          <div className="mt-1.5">
            <StatusBadge
              status={status ?? "ai"}
              agentName={conversation.agent_name}
              mine={mine}
            />
          </div>
        </div>
        <div className="flex shrink-0 gap-2">
          {!(status === "human" && mine) && (
            <Button
              className="h-9 gap-2 px-3 text-sm"
              loading={joinPending}
              onClick={onJoin}
            >
              <LuLogIn className="size-4" />
              {status === "human"
                ? "Preia conversația"
                : "Intră în conversație"}
            </Button>
          )}
          {(mine || status === "waiting") && (
            <Button
              className="h-9 gap-2 px-3 text-sm"
              loading={leavePending}
              onClick={onLeave}
            >
              <LuLogOut className="size-4" />
              {mine ? "Ieși din conversație" : "Închide cererea"}
            </Button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto flex w-full max-w-4xl flex-col gap-6">
          {(conversation.messages ?? []).map((message) => (
            <div key={message.id}>
              {message.role !== "system" && (
                <div
                  className={twJoin(
                    "text-muted mb-1 text-[11px]",
                    message.role === "user" && "text-right",
                  )}
                >
                  {message.role === "user"
                    ? studentName(student)
                    : message.role === "agent"
                      ? message.author_name || "Echipa"
                      : "Asistent AI"}{" "}
                  · {formatDateTime(message.created_at)}
                </div>
              )}
              <MessageItem
                message={{ ...message, server_id: message.id, complete: true }}
                readOnly
                loadAttachment={loadAttachment}
              />
            </div>
          ))}
          <div ref={bottomRef} />
        </div>
      </div>

      <div className="border-border border-t px-6 py-4">
        <div className="mx-auto max-w-4xl">
          <Alert className="mb-3">{actionError}</Alert>
          <div className="flex items-end gap-2">
            <Control.Textarea
              variant="compact"
              rows={2}
              aria-label="Mesaj către cursant"
              placeholder={`Scrie-i lui ${student.first_name || "cursant"}…`}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  send();
                }
              }}
            />
            <Button
              className="h-10 shrink-0 gap-2 px-3"
              loading={sendPending}
              disabled={!draft.trim()}
              onClick={send}
            >
              <LuSend className="size-4" />
              Trimite
            </Button>
          </div>
          <p className="text-muted mt-2 text-[11px]">
            {mine
              ? "Cursantul vede mesajele tale cu numele tău. Cât timp ești în conversație, asistentul AI nu răspunde."
              : "Când trimiți un mesaj intri automat în conversație, iar asistentul AI se oprește până ieși."}
          </p>
        </div>
      </div>
    </>
  );
};
