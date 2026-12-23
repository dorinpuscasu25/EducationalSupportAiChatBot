import type {
  Chat,
  ChatStatus,
  EscalationReason,
  MessageRole,
} from "@api/chats/response";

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
  escalation_reason?: EscalationReason;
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
};

/** What a team member said, and the message written from it. */
export type Dictation = { transcript: string; draft: string };
