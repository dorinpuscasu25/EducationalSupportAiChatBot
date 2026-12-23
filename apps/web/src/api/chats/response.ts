export type MessageFeedbackRating =
  | "helpful"
  | "not_helpful"
  | "incorrect_source";

/** Who answers the student: the assistant, or a person from the team. */
export type ChatStatus = "ai" | "waiting" | "human";

/**
 * Why the team is involved. student: asked for them · assistant: could not
 * help · review: the team approves answers before they are sent.
 */
export type EscalationReason = "student" | "assistant" | "review";

/**
 * user: the student · assistant: the AI · agent: a team member ·
 * system: a note such as "X joined the conversation" · draft: an answer the
 * team has not approved yet (only the team and administrators get it).
 */
export type MessageRole = "user" | "assistant" | "agent" | "system" | "draft";

/** A chat as listed in the sidebar. */
export interface ChatSummary {
  id: string;
  title: string;
  /** Absent in older answers: treat as "ai". */
  status?: ChatStatus;
  /** The team member in the conversation, while status is "human". */
  agent_name?: string;
  escalated_at?: string;
  escalation_reason?: EscalationReason;
  created_at: string;
  updated_at: string;
}

export interface Chat extends ChatSummary {
  messages?: ChatMessage[];
}

export interface ChatMessage {
  id: string;
  chat_id: string;
  role: MessageRole;
  content: string; // markdown raw
  /** The team member who wrote an agent message. */
  author_name?: string;
  /** Only in the admin's view of a conversation; students never get them. */
  sources?: Source[];
  feedback?: MessageFeedbackRating;
  feedback_note?: string;
  attachments?: Attachment[];
  created_at: string;
}

/** A file the student sent with a question. */
export interface Attachment {
  id: string;
  message_id: string;
  file_name: string;
  file_type: string; // ".pdf" | ".docx" | ".png" …
  mime_type: string;
  file_size: number; // bytes
  created_at: string;
}

/** A passage from the academy's materials that an answer relies on. */
export interface Source {
  /** The number the answer cites it by, e.g. [1]. */
  index: number;
  document_id: string;
  title: string;
  category?: string;
  path?: string;
  heading?: string;
  excerpt?: string;
  page_start?: number;
  page_end?: number;
  score?: number;
}
