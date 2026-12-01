import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { SupportApi } from "@api/support";
import type { InboxFilter } from "@api/support/response";
import { keys } from "../keys";

// The inbox refreshes on its own: a new request shows up without a reload,
// and an open conversation shows the student's messages as they arrive.
const INBOX_POLL_MS = 10_000;
const CONVERSATION_POLL_MS = 4_000;

export const useSupportInbox = (filter: InboxFilter, q: string) =>
  useQuery({
    queryKey: keys.support.inbox(filter, q),
    queryFn: () => SupportApi.inbox(filter, q),
    refetchInterval: INBOX_POLL_MS,
    placeholderData: keepPreviousData,
  });

export const useSupportSummary = (enabled = true) =>
  useQuery({
    queryKey: keys.support.summary(),
    queryFn: () => SupportApi.summary(),
    refetchInterval: INBOX_POLL_MS,
    enabled,
  });

export const useSupportConversation = (chatId?: string) =>
  useQuery({
    queryKey: keys.support.conversation(chatId ?? ""),
    queryFn: () => SupportApi.conversation(chatId ?? ""),
    enabled: !!chatId,
    refetchInterval: CONVERSATION_POLL_MS,
  });
