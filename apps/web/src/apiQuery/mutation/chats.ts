import { ChatsApi, type MessageFeedbackPayload } from "@api/chats";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { seedChatMessages, updateMessage } from "../chat-cache";

export const useSubmitMessageFeedback = (chatId?: string) => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      serverMessageId,
      rating,
      note,
    }: MessageFeedbackPayload & {
      /** Local cache id of the message. */
      messageId: string;
      /** Backend id, once the message has been saved. */
      serverMessageId: string;
    }) => {
      if (!chatId) throw Error("chatId required to submit feedback");
      return ChatsApi.submitMessageFeedback(chatId, serverMessageId, {
        rating,
        note,
      });
    },
    onSuccess: (_, { messageId, rating }) => {
      if (chatId) {
        updateMessage(queryClient, chatId, messageId, { feedback: rating });
      }
    },
  });
};

/** The student asks the academy team to step into the conversation. */
export const useRequestTeam = (chatId?: string) => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => {
      if (!chatId) throw Error("chatId required to ask the team");
      return ChatsApi.requestTeam(chatId);
    },
    onSuccess: (chat) => {
      if (chatId) seedChatMessages(queryClient, chatId, chat);
    },
  });
};
