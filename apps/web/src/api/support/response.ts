import type { Chat, ChatStatus, MessageRole } from "@api/chats/response";

export type InboxFilter = "waiting" | "mine" | "active" | "all";

export type InboxStudent = {
  id: string;
  first_name: string;
  last_name: string;
  email: string;
};

/** One conversation in the team's inbox. */
export type InboxItem = {
  id: string;
  title: string;
  status: ChatStatus;
  agent_name?: string;
  /** The caller is the team member in this conversation. */
  mine: boolean;
  escalated_at?: string;
  /** "student" asked for the team; "assistant" could not answer. */
  escalation_reason?: "student" | "assistant";
  updated_at: string;
  student: InboxStudent;
  last_message?: {
    role: MessageRole;
    content: string;
    author_name?: string;
    created_at: string;
  };
};

export type InboxSummary = { waiting: number; mine: number };

/** A conversation as the team sees it: with sources and the student. */
export type SupportConversation = Chat & {
  mine: boolean;
  student: InboxStudent;
  escalation_reason?: "student" | "assistant";
};
