import { useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { LuArrowLeft, LuShield } from "react-icons/lu";
import { ChatsApi } from "@api/chats";
import { SupportApi } from "@api/support";
import type { InboxFilter } from "@api/support/response";
import { useUser } from "@apiQuery/query/auth";
import {
  useSupportConversation,
  useSupportInbox,
  useSupportSummary,
} from "@apiQuery/query/support";
import {
  useSupportApprove,
  useSupportJoin,
  useSupportLeave,
  useSupportSend,
} from "@apiQuery/mutation/support";
import { PushNotice } from "@components/display/PushNotice";
import { SupportInboxPage } from "@components/page/SupportInboxPage";
import { AdminRoutes, HomeRoute, SupportRoutes } from "@config/routes";
import { usePushNotifications } from "@hooks/push.hook";
import { errorCode, errorMessage, errorText } from "@utils/errors";
import { Route } from "@routes/_auth/support";

/** Shows the sentence the server explains a refusal with. */
const readable = (error: unknown) => {
  throw new Error(errorText(errorCode(error) ?? ""));
};

export const SupportInboxContainer = () => {
  const navigate = useNavigate();
  const user = useUser();
  const { chatId } = Route.useSearch();
  const [filter, setFilter] = useState<InboxFilter>("waiting");
  const [search, setSearch] = useState("");

  const inbox = useSupportInbox(filter, search);
  const summary = useSupportSummary();
  const conversation = useSupportConversation(chatId);
  const join = useSupportJoin(chatId);
  const leave = useSupportLeave(chatId);
  const send = useSupportSend(chatId);
  const approve = useSupportApprove(chatId);
  const push = usePushNotifications();

  const select = (id?: string) => {
    [join, leave, send, approve].forEach((m) => m.reset());
    navigate({ to: SupportRoutes.Inbox, search: { chatId: id } });
  };
  const failed = join.error ?? leave.error ?? send.error ?? approve.error;

  return (
    <SupportInboxPage
      nav={
        <div className="flex items-center gap-1">
          {user.role === "admin" && (
            <Link
              to={AdminRoutes.Overview}
              className="text-muted hover:bg-pop hover:text-primary flex size-11 items-center justify-center rounded-lg"
              aria-label="Admin"
              title="Admin"
            >
              <LuShield className="size-4" />
            </Link>
          )}
          <Link
            to={HomeRoute}
            search={{ chatId: undefined }}
            className="text-muted hover:bg-pop hover:text-primary flex size-11 items-center justify-center rounded-lg"
            aria-label="Înapoi la platformă"
            title="Înapoi la platformă"
          >
            <LuArrowLeft className="size-4" />
          </Link>
        </div>
      }
      filter={filter}
      onFilter={setFilter}
      search={search}
      onSearch={setSearch}
      summary={summary.data}
      items={inbox.data}
      itemsLoading={inbox.isLoading}
      itemsError={inbox.error && errorMessage(inbox.error)}
      selectedId={chatId}
      onSelect={select}
      conversation={conversation.data}
      conversationLoading={conversation.isLoading}
      conversationError={
        conversation.error && !conversation.data
          ? errorMessage(
              conversation.error,
              "Conversația nu a putut fi încărcată.",
            )
          : null
      }
      loadAttachment={(attachmentId) =>
        ChatsApi.fetchFile(
          SupportApi.attachmentPath(chatId ?? "", attachmentId),
        )
      }
      onJoin={() => join.mutate()}
      onLeave={() => leave.mutate()}
      onSend={(content) => send.mutateAsync(content)}
      onApprove={(messageId, content) =>
        approve.mutateAsync({ messageId, content })
      }
      approvePending={approve.isPending}
      onDictate={(recording) =>
        SupportApi.dictate(chatId ?? "", recording).catch(readable)
      }
      onSaveAnswer={(question, answer) =>
        SupportApi.saveAnswer(question, answer).catch(readable)
      }
      joinPending={join.isPending}
      leavePending={leave.isPending}
      sendPending={send.isPending}
      actionError={failed && errorMessage(failed, "Acțiunea nu a reușit.")}
      pushNotice={
        <PushNotice
          state={push.state}
          busy={push.busy}
          error={push.error}
          onEnable={push.enable}
          onDisable={push.disable}
        />
      }
    />
  );
};
