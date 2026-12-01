import { describe, expect, test } from "vitest";
import { QueryClient } from "@tanstack/react-query";
import type { Message } from "@app_types/chat";
import { keys } from "./keys";
import { applyChatStatus, reconcileUserMessage } from "./chat-cache";

const NOW = "2026-01-01T00:00:00Z";
const QUESTION = "Ce prevede contractul de muncă?";

describe("CHAT-16 Failures are visible", () => {
  test("CHAT-16 retried (S55): the retry, not an earlier attempt the loader matched by text, becomes the saved question", () => {
    const queryClient = new QueryClient();
    // A loader ran mid-retry and matched the saved question to the first
    // unconfirmed one with its text: the attempt that was refused.
    queryClient.setQueryData<Message[]>(keys.chat.messages("chat-1"), [
      { id: "failed", role: "user", content: QUESTION, server_id: "m-saved" },
      { id: "error", role: "assistant", content: "Eroare: …", error: true },
      { id: "retry", role: "user", content: QUESTION },
    ]);

    reconcileUserMessage(queryClient, "chat-1", "retry", {
      id: "m-saved",
      chat_id: "chat-1",
      role: "user",
      content: QUESTION,
      created_at: NOW,
    });

    const messages = queryClient.getQueryData<Message[]>(
      keys.chat.messages("chat-1"),
    );
    expect(messages?.map(({ id, server_id }) => ({ id, server_id }))).toEqual([
      { id: "failed", server_id: undefined },
      { id: "error", server_id: undefined },
      { id: "retry", server_id: "m-saved" },
    ]);
  });
});

describe("team escalation", () => {
  test("the chat waits for the team and the note shows once after the answer", () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(keys.chat.meta("chat-1"), {
      id: "chat-1",
      title: "T",
      status: "ai",
      created_at: NOW,
      updated_at: NOW,
    });
    queryClient.setQueryData<Message[]>(keys.chat.messages("chat-1"), [
      { id: "q", role: "user", content: QUESTION },
      {
        id: "a",
        role: "assistant",
        content: "Am anunțat echipa.",
        complete: true,
      },
    ]);
    const note = {
      id: "n-1",
      chat_id: "chat-1",
      role: "system" as const,
      content: "Am anunțat echipa academiei.",
      created_at: NOW,
    };
    applyChatStatus(queryClient, "chat-1", {
      status: "waiting",
      message: note,
    });
    applyChatStatus(queryClient, "chat-1", {
      status: "waiting",
      message: note,
    });

    expect(
      queryClient.getQueryData<{ status: string }>(keys.chat.meta("chat-1"))
        ?.status,
    ).toBe("waiting");
    const messages = queryClient.getQueryData<Message[]>(
      keys.chat.messages("chat-1"),
    );
    expect(messages?.map((m) => m.role)).toEqual([
      "user",
      "assistant",
      "system",
    ]);
  });
});
