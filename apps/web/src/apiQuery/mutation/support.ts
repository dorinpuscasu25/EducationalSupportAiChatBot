import { useMutation, useQueryClient } from "@tanstack/react-query";
import { SupportApi } from "@api/support";
import type { SupportConversation } from "@api/support/response";
import { keys } from "../keys";

// Joining, leaving and writing change both the conversation and the inbox.
function useSupportAction<TVariables, TResult>(
  chatId: string | undefined,
  action: (chatId: string, variables: TVariables) => Promise<TResult>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (variables: TVariables) => {
      if (!chatId) throw Error("chatId required");
      return action(chatId, variables);
    },
    onSuccess: (result) => {
      if (!chatId) return;
      if (result && typeof result === "object" && "student" in result) {
        queryClient.setQueryData<SupportConversation>(
          keys.support.conversation(chatId),
          result as unknown as SupportConversation,
        );
      } else {
        queryClient.invalidateQueries({
          queryKey: keys.support.conversation(chatId),
        });
      }
      queryClient.invalidateQueries({
        queryKey: [...keys.support.all(), "inbox"],
      });
      queryClient.invalidateQueries({ queryKey: keys.support.summary() });
    },
  });
}

export const useSupportJoin = (chatId?: string) =>
  useSupportAction(chatId, (id, _: void) => SupportApi.join(id));

export const useSupportLeave = (chatId?: string) =>
  useSupportAction(chatId, (id, _: void) => SupportApi.leave(id));

export const useSupportApprove = (chatId?: string) =>
  useSupportAction(
    chatId,
    (id, { messageId, content }: { messageId: string; content: string }) =>
      SupportApi.approve(id, messageId, content),
  );

export const useSupportSend = (chatId?: string) =>
  useSupportAction(chatId, (id, content: string) =>
    SupportApi.send(id, content),
  );
