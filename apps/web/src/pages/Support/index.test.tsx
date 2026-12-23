import { describe, expect, test } from "vitest";
import userEvent from "@testing-library/user-event";
import { screen, waitFor } from "@test/render";
import { renderApp } from "@test/router";
import { apiCalls, mockApi, shellApi, testUser } from "@test/api";

const NOW = "2026-01-01T00:00:00Z";
const student = {
  id: "s-1",
  first_name: "Ana",
  last_name: "Pop",
  email: "ana@e2e.test",
};

const item = {
  id: "chat-1",
  title: "Termene",
  status: "waiting",
  mine: false,
  escalated_at: NOW,
  escalation_reason: "assistant",
  updated_at: NOW,
  student,
  last_message: {
    role: "user",
    content: "Până când predau tema?",
    created_at: NOW,
  },
};

const conversation = (status: string, mine: boolean, extra: object[] = []) => ({
  id: "chat-1",
  title: "Termene",
  status,
  mine,
  student,
  created_at: NOW,
  updated_at: NOW,
  messages: [
    {
      id: "q",
      chat_id: "chat-1",
      role: "user",
      content: "Până când predau tema?",
      created_at: NOW,
    },
    ...extra,
  ],
});

describe("team inbox", () => {
  test("a student is not let in", async () => {
    mockApi({ ...shellApi(testUser({ role: "user" })) });
    const { router } = await renderApp({ at: "/support" });
    await waitFor(() =>
      expect(router.state.location.pathname).toBe("/sessions"),
    );
  });

  test("a support member sees the waiting request, opens it and answers the student", async () => {
    let sent = false;
    mockApi({
      ...shellApi(
        testUser({
          role: "support",
          first_name: "Florentina",
          last_name: "D.",
        }),
      ),
      "GET /support/chats": [item],
      "GET /support/summary": { waiting: 1, mine: 0 },
      "GET /support/chats/chat-1": () =>
        sent
          ? conversation("human", true, [
              {
                id: "a",
                chat_id: "chat-1",
                role: "agent",
                author_name: "Florentina D.",
                content: "Vineri, ora 18.",
                created_at: NOW,
              },
            ])
          : conversation("waiting", false),
      "POST /support/chats/chat-1/messages": () => {
        sent = true;
        return {
          id: "a",
          chat_id: "chat-1",
          role: "agent",
          content: "Vineri, ora 18.",
          created_at: NOW,
        };
      },
    });
    await renderApp({ at: "/support" });

    await userEvent.click(
      await screen.findByRole("button", { name: /Ana Pop/ }),
    );
    expect(
      await screen.findByRole("button", { name: /Intră în conversație/ }),
    ).toBeInTheDocument();

    await userEvent.type(
      screen.getByRole("textbox", { name: "Mesaj către cursant" }),
      "Vineri, ora 18.",
    );
    await userEvent.click(screen.getByRole("button", { name: /Trimite/ }));

    await waitFor(() =>
      expect(
        apiCalls().find(
          (c) =>
            c.method === "POST" && c.path === "/support/chats/chat-1/messages",
        )?.body,
      ).toEqual({ content: "Vineri, ora 18." }),
    );
    expect(
      await screen.findByRole("button", { name: /Ieși din conversație/ }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("textbox", { name: "Mesaj către cursant" }),
    ).toHaveValue("");
  });

  test("a draft answer is corrected, approved and sent, then saved for later", async () => {
    let approved = false;
    mockApi({
      ...shellApi(testUser({ role: "support" })),
      "GET /support/chats": [{ ...item, escalation_reason: "review" }],
      "GET /support/summary": { waiting: 1, mine: 0 },
      "GET /support/chats/chat-1": () => ({
        ...conversation(approved ? "ai" : "waiting", false, [
          {
            id: "d",
            chat_id: "chat-1",
            role: approved ? "assistant" : "draft",
            content: approved ? "Răspuns corectat" : "Răspuns AI",
            created_at: NOW,
          },
        ]),
        escalation_reason: "review",
      }),
      "POST /support/chats/chat-1/drafts/d/approve": () => {
        approved = true;
        return conversation("ai", false, [
          {
            id: "d",
            chat_id: "chat-1",
            role: "assistant",
            content: "Răspuns corectat",
            created_at: NOW,
          },
        ]);
      },
      "POST /support/knowledge": { id: "k" },
    });
    await renderApp({ at: "/support?chatId=chat-1" });
    const box = await screen.findByRole("textbox", {
      name: "Răspunsul de verificat",
    });
    expect(box).toHaveValue("Răspuns AI");
    // Closing the request would lose the answer.
    expect(
      screen.queryByRole("button", { name: /Închide cererea/ }),
    ).not.toBeInTheDocument();
    await userEvent.clear(box);
    await userEvent.type(box, "Răspuns corectat");
    await userEvent.click(
      screen.getByRole("button", { name: /Aprobă și trimite/ }),
    );
    await userEvent.click(
      await screen.findByRole("button", {
        name: /Salvează ca răspuns aprobat/,
      }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Salvează" }));
    expect(await screen.findByText(/Salvat/)).toBeInTheDocument();
    const posts = apiCalls().filter((c) => c.method === "POST");
    expect(posts.map((c) => c.body)).toEqual([
      { content: "Răspuns corectat" },
      { question: "Până când predau tema?", answer: "Răspuns corectat" },
    ]);
  });
});
