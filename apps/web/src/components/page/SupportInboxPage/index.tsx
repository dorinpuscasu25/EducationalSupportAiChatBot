import { useEffect, useRef, useState, type FC, type ReactNode } from "react";
import {
  LuArrowLeft,
  LuBookmarkPlus,
  LuHeadset,
  LuLogIn,
  LuLogOut,
  LuMic,
  LuSearch,
  LuSend,
} from "react-icons/lu";
import { twJoin } from "tailwind-merge";
import type {
  Dictation,
  InboxFilter,
  InboxItem,
  InboxSummary,
  SupportConversation,
} from "@api/support/response";
import type {
  ChatMessage,
  EscalationReason,
  MessageRole,
} from "@api/chats/response";
import { Button } from "@components/core/Button";
import { Control } from "@components/core/Control";
import { Alert } from "@components/display/Alert";
import { Badge } from "@components/display/Badge";
import { MessageItem } from "@components/display/Chat";
import { RecordingBar } from "@components/display/Recorder";
import { useRecorder } from "@hooks/recorder.hook";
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
  draft: "De verificat",
  agent: "Echipa",
  system: "",
};

/** Who is answering this conversation, in a word or two. */
const StatusBadge: FC<{
  status: string;
  reason?: EscalationReason;
  agentName?: string;
  mine: boolean;
}> = ({ status, reason, agentName, mine }) =>
  status === "waiting" ? (
    <Badge variant="pill">
      {reason === "review" ? "De verificat" : "Așteaptă echipa"}
    </Badge>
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
  /** Send a draft answer, as edited, to the student. */
  onApprove: (messageId: string, content: string) => Promise<unknown>;
  approvePending?: boolean;
  /** Turn a recording into a message; rejects with a readable message. */
  onDictate: (recording: File) => Promise<Dictation>;
  /** Teach the assistant this answer for similar questions. */
  onSaveAnswer: (question: string, answer: string) => Promise<unknown>;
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
    <div className="bg-background/40 text-primary flex h-full min-h-0 min-w-0 overflow-hidden">
      <aside
        className={twJoin(
          "border-border bg-pop/20 min-h-0 w-full min-w-0 flex-col border-r md:flex md:w-96 md:shrink-0",
          selectedId ? "hidden" : "flex",
        )}
      >
        <InboxList {...props} />
      </aside>
      <main
        className={twJoin(
          "min-h-0 min-w-0 flex-1 flex-col",
          selectedId ? "flex" : "hidden md:flex",
        )}
      >
        {selectedId ? (
          <ConversationPane key={selectedId} {...props} />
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
    <div className="border-border shrink-0 border-b px-4 py-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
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
                "min-h-11 rounded-lg px-3 py-2 text-xs transition-colors",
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
    <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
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
                    reason={item.escalation_reason}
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
                          ? " · asistentul a cerut ajutor"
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

/**
 * A text box whose text can also be dictated: the recording comes back as a
 * written message the team member checks before anything is sent.
 */
const Composer: FC<{
  label: string;
  placeholder?: string;
  rows: number;
  value: string;
  onChange: (value: string) => void;
  onSubmit?: () => void;
  onDictate: Props["onDictate"];
  children?: ReactNode;
}> = ({
  label,
  placeholder,
  rows,
  value,
  onChange,
  onSubmit,
  onDictate,
  children,
}) => {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string>();
  const [dictated, setDictated] = useState<Dictation>();
  const recorder = useRecorder((recording) => {
    setPending(true);
    setError(undefined);
    onDictate(recording)
      .then(
        (result) => {
          setDictated(result);
          onChange(result.draft);
        },
        (reason: Error) => setError(reason.message),
      )
      .finally(() => setPending(false));
  });
  const problem = error ?? recorder.error;

  if (recorder.state === "recording") {
    return (
      <RecordingBar recorder={recorder} finishLabel="Gata, scrie mesajul" />
    );
  }
  return (
    <div>
      <div className="flex items-end gap-2">
        <Control.Textarea
          variant="compact"
          rows={dictated ? Math.max(rows, 5) : rows}
          aria-label={label}
          placeholder={pending ? "Scriu mesajul din dictare…" : placeholder}
          value={value}
          disabled={pending}
          onChange={(event) => {
            onChange(event.target.value);
            if (!event.target.value) setDictated(undefined);
          }}
          onKeyDown={(event) => {
            if (!onSubmit || event.key !== "Enter" || event.shiftKey) return;
            event.preventDefault();
            onSubmit();
          }}
        />
        <Button
          size="icon"
          className="shrink-0 p-2"
          // Disabled while tapped: the tap effect would keep it dimmed.
          animate={false}
          aria-label={`Dictează: ${label}`}
          title="Dictează, iar asistentul scrie mesajul"
          loading={pending}
          disabled={recorder.state !== "idle"}
          onClick={recorder.start}
        >
          {!pending && <LuMic className="size-5" />}
        </Button>
        {children}
      </div>
      {problem && <Alert className="mt-2">{problem}</Alert>}
      {dictated && value === dictated.draft && (
        <p role="status" className="text-muted mt-2 text-xs">
          Am scris mesajul din dictarea ta. Verifică-l înainte să îl trimiți.{" "}
          {dictated.transcript !== dictated.draft && (
            <button
              type="button"
              className="hover:text-primary min-h-6 underline"
              onClick={() => onChange(dictated.transcript)}
            >
              Pune exact ce am spus
            </button>
          )}
        </p>
      )}
    </div>
  );
};

/** An answer waiting for approval: change it if needed, then send it. */
const DraftReview: FC<
  Pick<Props, "onApprove" | "approvePending" | "onDictate"> & {
    message: ChatMessage;
  }
> = ({ message, onApprove, approvePending, onDictate }) => {
  const [text, setText] = useState(message.content);
  return (
    <div className="border-border bg-pop/30 mt-2 rounded-xl border p-3">
      <Composer
        label="Răspunsul de verificat"
        rows={8}
        value={text}
        onChange={setText}
        onDictate={onDictate}
      />
      <Button
        className="mt-3 w-full gap-2 sm:w-auto"
        loading={approvePending}
        disabled={!text.trim()}
        onClick={() => {
          onApprove(message.id, text.trim()).catch(() => undefined);
        }}
      >
        <LuSend className="size-4" /> Aprobă și trimite
      </Button>
    </div>
  );
};

/** Keeps a good answer for similar questions, after the names are removed. */
const SaveAnswer: FC<{
  question: string;
  answer: string;
  onSave: Props["onSaveAnswer"];
}> = ({ question, answer, onSave }) => {
  const [state, setState] = useState<"closed" | "open" | "saving" | "saved">(
    "closed",
  );
  const [error, setError] = useState<string>();
  const [q, setQ] = useState(question);
  const [a, setA] = useState(answer);
  if (state === "saved") {
    return (
      <p role="status" className="text-muted mt-1 text-xs">
        Salvat. Asistentul îl folosește de acum.
      </p>
    );
  }
  if (state === "closed") {
    return (
      <button
        type="button"
        onClick={() => setState("open")}
        className="text-muted hover:text-primary mt-1 flex min-h-11 items-center gap-1.5 text-xs"
      >
        <LuBookmarkPlus className="size-4" /> Salvează ca răspuns aprobat
      </button>
    );
  }
  return (
    <div className="border-border bg-pop/30 mt-2 space-y-3 rounded-xl border p-3">
      <p className="text-soft text-xs leading-5">
        Asistentul va folosi textul pentru toate cursantele. Scoate numele,
        salonul și orice date personale.
      </p>
      <Control.Label label="Întrebarea">
        <Control.Textarea
          variant="compact"
          rows={2}
          value={q}
          onChange={(event) => setQ(event.target.value)}
        />
      </Control.Label>
      <Control.Label label="Răspunsul">
        <Control.Textarea
          variant="compact"
          rows={5}
          value={a}
          onChange={(event) => setA(event.target.value)}
        />
      </Control.Label>
      {error && <Alert>{error}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button
          loading={state === "saving"}
          disabled={!q.trim() || !a.trim()}
          onClick={() => {
            setState("saving");
            setError(undefined);
            onSave(q.trim(), a.trim()).then(
              () => setState("saved"),
              (reason: Error) => {
                setError(reason.message);
                setState("open");
              },
            );
          }}
        >
          Salvează
        </Button>
        <Button variant="ghost" onClick={() => setState("closed")}>
          Renunță
        </Button>
      </div>
    </div>
  );
};

/** The student's last question before the message at `index`. */
const questionBefore = (messages: ChatMessage[], index: number) =>
  messages
    .slice(0, index)
    .reverse()
    .find((message) => message.role === "user")?.content ?? "";

const ConversationPane: FC<Props> = ({
  conversation,
  conversationLoading,
  conversationError,
  onSelect,
  loadAttachment,
  onJoin,
  onLeave,
  onSend,
  onApprove,
  approvePending,
  onDictate,
  onSaveAnswer,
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
      className="text-muted hover:text-primary flex min-h-11 items-center gap-1 text-sm md:hidden"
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
  const messages = conversation.messages ?? [];
  const hasDrafts = messages.some((message) => message.role === "draft");
  return (
    <>
      <div className="border-border flex shrink-0 flex-col gap-3 border-b px-4 py-3 sm:flex-row sm:flex-wrap sm:items-start sm:justify-between sm:px-6 sm:py-4">
        <div className="flex min-w-0 items-start gap-3">
          {header}
          <div className="min-w-0">
            <h2 className="truncate font-semibold">{studentName(student)}</h2>
            <p className="text-muted hidden truncate text-xs sm:block">
              {student.email} · {conversation.title || "Conversație"}
            </p>
            <div className="mt-1.5">
              <StatusBadge
                status={status ?? "ai"}
                reason={conversation.escalation_reason}
                agentName={conversation.agent_name}
                mine={mine}
              />
            </div>
          </div>
        </div>
        <div className="flex w-full flex-wrap gap-2 sm:w-auto">
          {!(status === "human" && mine) && (
            <Button
              className="min-h-11 flex-1 gap-2 px-3 text-sm sm:flex-none"
              loading={joinPending}
              onClick={onJoin}
            >
              <LuLogIn className="size-4" />
              {status === "human"
                ? "Preia conversația"
                : "Intră în conversație"}
            </Button>
          )}
          {(mine || (status === "waiting" && !hasDrafts)) && (
            <Button
              className="min-h-11 flex-1 gap-2 px-3 text-sm sm:flex-none"
              loading={leavePending}
              onClick={onLeave}
            >
              <LuLogOut className="size-4" />
              {mine ? "Ieși din conversație" : "Închide cererea"}
            </Button>
          )}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-3 py-4 sm:px-6 sm:py-6">
        <div className="mx-auto flex w-full max-w-4xl flex-col gap-6">
          {messages.map((message, index) => (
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
              {message.role === "draft" && (
                <DraftReview
                  message={message}
                  onApprove={onApprove}
                  approvePending={approvePending}
                  onDictate={onDictate}
                />
              )}
              {(message.role === "agent" || message.role === "assistant") &&
                message.content && (
                  <SaveAnswer
                    question={questionBefore(messages, index)}
                    answer={message.content}
                    onSave={onSaveAnswer}
                  />
                )}
            </div>
          ))}
          <div ref={bottomRef} />
        </div>
      </div>

      <div className="border-border shrink-0 border-t px-3 py-3 sm:px-6 sm:py-4">
        <div className="mx-auto max-w-4xl">
          <Alert className="mb-3">{actionError}</Alert>
          <Composer
            label="Mesaj către cursant"
            placeholder={`Scrie-i lui ${student.first_name || "cursant"}…`}
            rows={2}
            value={draft}
            onChange={setDraft}
            onSubmit={send}
            onDictate={onDictate}
          >
            <Button
              aria-label="Trimite mesajul către cursant"
              className="min-h-11 shrink-0 gap-2 px-3"
              loading={sendPending}
              disabled={!draft.trim()}
              onClick={send}
            >
              <LuSend className="size-4" />
              <span className="hidden sm:inline">Trimite</span>
            </Button>
          </Composer>
          <p className="text-muted mt-2 hidden text-[11px] sm:block">
            {mine
              ? "Cursantul vede mesajele tale cu numele tău. Cât timp ești în conversație, asistentul AI nu răspunde."
              : hasDrafts
                ? "Dacă trimiți mesajul tău de aici, el înlocuiește răspunsul de verificat, iar tu intri în conversație."
                : "Când trimiți un mesaj intri automat în conversație, iar asistentul AI se oprește până ieși."}
          </p>
        </div>
      </div>
    </>
  );
};
