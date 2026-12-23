import type { FC } from "react";
import { ChatPage } from "@components/page/ChatPage";
import { RequestTeamButton, TeamStatus } from "@components/display/Chat";
import { PushNotice } from "@components/display/PushNotice";
import {
  useChatMessages,
  useChatMeta,
  useChatSync,
  useChatTurn,
} from "@apiQuery/query/chats";
import { useRequestTeam } from "@apiQuery/mutation/chats";
import { usePushNotifications } from "@hooks/push.hook";
import { errorMessage } from "@utils/errors";
import { MessageContainer } from "./MessageContainer";

/** The chat form fields, as the streaming endpoints expect them. */
function chatPayload(message: string, files: File[] = []) {
  const formData = new FormData();
  formData.append("content", message);
  files.forEach((file) => formData.append("files", file));
  return formData;
}

type Props = {
  /** The chat, once the backend has created it. */
  chatId?: string;
  /** Where its messages live: the chat id, or the draft key of a new chat. */
  chatKey: string;
  /** Start a new chat (no chatId yet) or send into the open one. */
  onSend: (payload: FormData) => void;
};

export const ChatContainer: FC<Props> = ({ chatId, chatKey, onSend }) => {
  const messages = useChatMessages(chatKey);
  const meta = useChatMeta(chatId);
  const { streaming } = useChatTurn(chatKey);
  // Sent, and nothing of the answer has arrived yet. With a team member in
  // the conversation nothing is generated, so there is nothing to wait for.
  const waiting =
    streaming && messages.at(-1)?.role === "user" && meta?.status !== "human";
  useChatSync(chatId, streaming);
  const requestTeam = useRequestTeam(chatId);
  const push = usePushNotifications();
  const status = meta?.status ?? "ai";
  // Waiting for approval, not for a person: they can still ask for one.
  const inReview = status === "waiting" && meta?.escalation_reason === "review";

  return (
    <ChatPage
      chatId={chatId}
      meta={meta}
      headerAction={
        chatId && (status === "ai" || inReview) ? (
          <RequestTeamButton
            pending={requestTeam.isPending}
            onRequest={() => requestTeam.mutate()}
          />
        ) : undefined
      }
      banner={
        chatId ? (
          <TeamStatus
            status={status}
            reason={meta?.escalation_reason}
            agentName={meta?.agent_name}
            error={
              requestTeam.error &&
              errorMessage(requestTeam.error, "Nu am putut anunța echipa.")
            }
          >
            <PushNotice
              compact
              state={push.state}
              busy={push.busy}
              error={push.error}
              onEnable={push.enable}
            />
          </TeamStatus>
        ) : undefined
      }
      messages={messages}
      renderMessage={(messageId, handlers) => (
        <MessageContainer
          chatId={chatId}
          chatKey={chatKey}
          messageId={messageId}
          {...handlers}
        />
      )}
      streamInProgress={streaming}
      loadingMessage={waiting}
      onSubmitMessage={(message, files) => onSend(chatPayload(message, files))}
    />
  );
};
