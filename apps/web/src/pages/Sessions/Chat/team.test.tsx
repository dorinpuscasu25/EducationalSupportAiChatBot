import { describe, expect, test } from "vitest";
import userEvent from "@testing-library/user-event";
import { screen } from "@test/render";
import { renderApp } from "@test/router";
import { apiCalls, mockApi, shellApi } from "@test/api";

const NOW = "2026-01-01T00:00:00Z";

const chat = (status: string, extra: object = {}, messages: object[] = []) => ({
  id: "chat-1",
  title: "Termene",
  status,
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
    ...messages,
  ],
  ...extra,
});

describe("talking with the academy team", () => {
  test("the student asks for the team: the request is sent and the chat waits for a colleague", async () => {
    mockApi({
      ...shellApi(),
      "GET /chats/chat-1": chat("ai"),
      "POST /chats/chat-1/team": chat("waiting", {}, [
        {
          id: "n",
          chat_id: "chat-1",
          role: "system",
          content: "Am anunțat echipa academiei.",
          created_at: NOW,
        },
      ]),
    });
    await renderApp({ at: "/sessions?chatId=chat-1" });

    await userEvent.click(
      await screen.findByRole("button", { name: /Vorbește cu echipa/ }),
    );

    expect(
      await screen.findByText(/Ai cerut ajutorul echipei academiei/),
    ).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(
      "Am anunțat echipa academiei.",
    );
    expect(
      apiCalls().some(
        (c) => c.method === "POST" && c.path === "/chats/chat-1/team",
      ),
    ).toBe(true);
    expect(
      screen.queryByRole("button", { name: /Vorbește cu echipa/ }),
    ).not.toBeInTheDocument();
  });

  test("with a colleague in the conversation, the student sees who it is and their messages", async () => {
    mockApi({
      ...shellApi(),
      "GET /chats/chat-1": chat("human", { agent_name: "Florentina D." }, [
        {
          id: "j",
          chat_id: "chat-1",
          role: "system",
          content: "Florentina D. s-a conectat la conversație.",
          created_at: NOW,
        },
        {
          id: "a",
          chat_id: "chat-1",
          role: "agent",
          author_name: "Florentina D.",
          content: "Pentru fluxul tău termenul este vineri.",
          created_at: NOW,
        },
      ]),
    });
    await renderApp({ at: "/sessions?chatId=chat-1" });

    expect(await screen.findByText(/Vorbești acum cu/)).toHaveTextContent(
      "Florentina D.",
    );
    expect(screen.getByText(/termenul este vineri/)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Vorbește cu echipa/ }),
    ).not.toBeInTheDocument();
  });
});
