import { afterEach, describe, expect, test, vi } from "vitest";
import userEvent from "@testing-library/user-event";
import { screen, waitFor } from "@test/render";
import { renderApp } from "@test/router";
import { apiCalls, mockApi, shellApi, sseResponse, testUser } from "@test/api";

const NOW = "2026-01-01T00:00:00Z";
const stopTrack = vi.fn();

/** A microphone that hands over one chunk when stopped. */
class FakeRecorder {
  static isTypeSupported = (mime: string) => mime === "audio/mp4";
  state = "inactive";
  ondataavailable?: (event: { data: Blob }) => void;
  onstop?: () => void;
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob(["sunet"]) });
    this.onstop?.();
  }
}

function microphone(
  getUserMedia = async () => ({
    getTracks: () => [{ stop: stopTrack }],
  }),
) {
  vi.stubGlobal("MediaRecorder", FakeRecorder);
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: { getUserMedia },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  stopTrack.mockClear();
  Reflect.deleteProperty(navigator, "mediaDevices");
});

const MIC = "Înregistrează un mesaj vocal";

describe("voice messages", () => {
  test("a recording is sent at once and shows the words the server heard", async () => {
    microphone();
    mockApi({
      ...shellApi(testUser()),
      "POST /chats/start/stream": sseResponse([
        { event: "chat_created", data: { chat_id: "c1" } },
        { text: "Hai să calculăm." },
        { event: "assistant_saved", data: { message_id: "a1" } },
        {
          event: "done",
          data: {
            user_message_id: "u1",
            user_message: {
              id: "u1",
              chat_id: "c1",
              role: "user",
              content: "Cum calculez comisionul?",
              attachments: [
                {
                  id: "f1",
                  message_id: "u1",
                  file_name: "mesaj-vocal.m4a",
                  file_type: ".m4a",
                  mime_type: "audio/mp4",
                  file_size: 5,
                  created_at: NOW,
                },
              ],
              created_at: NOW,
            },
          },
        },
      ]),
    });
    await renderApp({ at: "/sessions" });
    await userEvent.click(await screen.findByRole("button", { name: MIC }));
    await userEvent.click(
      await screen.findByRole("button", { name: "Trimite mesajul vocal" }),
    );

    expect(
      await screen.findByText("Cum calculez comisionul?"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Ascultă mesajul vocal/ }),
    ).toBeInTheDocument();
    const body = apiCalls().find((c) => c.path === "/chats/start/stream")
      ?.body as FormData;
    expect((body.get("files") as File).name).toBe("mesaj-vocal.m4a");
    expect(stopTrack).toHaveBeenCalled();
  });

  test("a cancelled recording is not sent and turns the microphone off", async () => {
    microphone();
    mockApi(shellApi(testUser()));
    await renderApp({ at: "/sessions" });
    await userEvent.click(await screen.findByRole("button", { name: MIC }));
    await userEvent.click(
      await screen.findByRole("button", { name: "Renunță la înregistrare" }),
    );
    expect(await screen.findByRole("button", { name: MIC })).toBeEnabled();
    expect(stopTrack).toHaveBeenCalled();
    expect(apiCalls().some((c) => c.method === "POST")).toBe(false);
  });

  test("a refused microphone explains what to do", async () => {
    microphone(async () => {
      throw new DOMException("no", "NotAllowedError");
    });
    mockApi(shellApi(testUser()));
    await renderApp({ at: "/sessions" });
    await userEvent.click(await screen.findByRole("button", { name: MIC }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(/microfon/),
    );
  });

  test("an answer under review shows the note, not an error", async () => {
    mockApi({
      ...shellApi(testUser()),
      "POST /chats/start/stream": sseResponse([
        { event: "chat_created", data: { chat_id: "c2" } },
        {
          event: "chat_status",
          data: {
            status: "waiting",
            escalation_reason: "review",
            message: {
              id: "n1",
              chat_id: "c2",
              role: "system",
              content: "Am primit întrebarea.",
              created_at: NOW,
            },
          },
        },
        { event: "done", data: { user_message_id: "u1" } },
      ]),
    });
    await renderApp({ at: "/sessions" });
    await userEvent.type(
      await screen.findByRole("textbox", { name: "Întrebarea ta" }),
      "Ce fac?{Enter}",
    );
    expect(
      await screen.findByText("Am primit întrebarea."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Echipa verifică răspunsul înainte/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/nu a putut fi generat/)).not.toBeInTheDocument();
  });
});
