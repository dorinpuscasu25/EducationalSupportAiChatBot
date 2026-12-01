import { describe, expect, test } from "vitest";
import { render, screen } from "@test/render";
import { MessageItem } from "./MessageItem";
import { TeamStatus } from "./TeamStatus";

describe("messages from the academy team", () => {
  test("a team member's message carries their name; a system note is a note", () => {
    render(
      <>
        <MessageItem
          message={{
            id: "s-1",
            role: "system",
            content: "Florentina D. s-a conectat la conversație.",
            complete: true,
          }}
        />
        <MessageItem
          message={{
            id: "a-1",
            role: "agent",
            author_name: "Florentina D.",
            content: "Termenul pentru fluxul tău este vineri.",
            complete: true,
          }}
          onFeedback={async () => undefined}
        />
      </>,
    );
    expect(screen.getByRole("note")).toHaveTextContent(
      "Florentina D. s-a conectat la conversație.",
    );
    expect(screen.getByText("Florentina D.")).toBeInTheDocument();
    expect(screen.getByText(/fluxul tău este vineri/)).toBeInTheDocument();
    // Only the assistant's answers are rated.
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  test("the banner says who the student talks with, and nothing while the AI answers", () => {
    const { rerender } = render(<TeamStatus status="ai" />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();

    rerender(<TeamStatus status="waiting" />);
    expect(screen.getByRole("status")).toHaveTextContent(
      "Ai cerut ajutorul echipei academiei",
    );

    rerender(<TeamStatus status="human" agentName="Florentina D." />);
    expect(screen.getByRole("status")).toHaveTextContent(
      "Vorbești acum cu Florentina D.",
    );
  });
});
