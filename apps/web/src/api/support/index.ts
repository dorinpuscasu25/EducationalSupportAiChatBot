import { HTTP } from "@api/http";
import type { ChatMessage } from "@api/chats/response";
import type {
  Dictation,
  InboxFilter,
  InboxItem,
  InboxSummary,
  SupportConversation,
} from "./response";

// The academy team's inbox (admins and support members).
export const SupportApi = {
  inbox(filter: InboxFilter, q = "") {
    const params = new URLSearchParams({ filter });
    if (q.trim()) params.set("q", q.trim());
    return HTTP.get<InboxItem[]>(`/support/chats?${params}`);
  },
  summary() {
    return HTTP.get<InboxSummary>("/support/summary");
  },
  conversation(chatId: string) {
    return HTTP.get<SupportConversation>(`/support/chats/${chatId}`);
  },
  join(chatId: string) {
    return HTTP.post<SupportConversation>(`/support/chats/${chatId}/join`);
  },
  leave(chatId: string) {
    return HTTP.post<SupportConversation>(`/support/chats/${chatId}/leave`);
  },
  send(chatId: string, content: string) {
    return HTTP.post<ChatMessage>(`/support/chats/${chatId}/messages`, {
      content,
    });
  },
  /** Send a draft answer, as edited, to the student. */
  approve(chatId: string, messageId: string, content: string) {
    return HTTP.post<SupportConversation>(
      `/support/chats/${chatId}/drafts/${messageId}/approve`,
      { content },
    );
  },
  /** Write a message from a recording; nothing is sent to the student. */
  dictate(chatId: string, recording: File) {
    const data = new FormData();
    data.append("files", recording);
    return HTTP.post<Dictation>(`/support/chats/${chatId}/dictate`, data);
  },
  /** Teach the assistant an answer the team stands behind. */
  saveAnswer(question: string, answer: string) {
    return HTTP.post("/support/knowledge", { question, answer });
  },
  attachmentPath(chatId: string, attachmentId: string) {
    return `/support/chats/${chatId}/attachments/${attachmentId}`;
  },
};
