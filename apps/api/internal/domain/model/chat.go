package model

import (
	"time"

	"gorm.io/datatypes"
	"gorm.io/gorm"
)

// Chat statuses: who answers the student.
const (
	ChatStatusAI      = "ai"      // the assistant answers
	ChatStatusWaiting = "waiting" // the team was asked to step in; the assistant still answers
	ChatStatusHuman   = "human"   // a team member joined; the assistant is silent
)

// Message roles. Agent and system messages come from the support inbox.
const (
	MessageRoleUser      = "user"
	MessageRoleAssistant = "assistant"
	MessageRoleAgent     = "agent"  // a team member writing in the chat
	MessageRoleSystem    = "system" // "X joined", "the team was notified"…
	// MessageRoleDraft is an answer waiting for the team's approval. Students
	// never receive it; once approved it becomes an assistant message.
	MessageRoleDraft = "draft"
)

type Chat struct {
	ID     string `gorm:"primaryKey;type:uuid;default:gen_random_uuid()" json:"id"`
	UserID string `gorm:"type:uuid;index;not null" json:"-"`
	User   User   `gorm:"foreignKey:UserID" json:"-"`
	Title  string `gorm:"size:255" json:"title"`
	Status string `gorm:"size:20;not null;default:'ai';index" json:"status"`
	// AgentID is the team member in the conversation while Status is human.
	AgentID     *string    `gorm:"type:uuid" json:"-"`
	AgentName   string     `gorm:"size:255" json:"agent_name,omitempty"`
	EscalatedAt *time.Time `json:"escalated_at,omitempty"`
	// EscalationReason: "student" (asked for the team), "assistant"
	// (could not answer) or "review" (answers wait for approval).
	EscalationReason string         `gorm:"size:20" json:"escalation_reason,omitempty"`
	Messages         []ChatMessage  `gorm:"foreignKey:ChatID" json:"messages,omitempty"`
	CreatedAt        time.Time      `json:"created_at"`
	UpdatedAt        time.Time      `json:"updated_at"`
	DeletedAt        gorm.DeletedAt `gorm:"index" json:"-"`
}

type ChatMessage struct {
	ID      string `gorm:"primaryKey;type:uuid;default:gen_random_uuid()" json:"id"`
	ChatID  string `gorm:"type:uuid;index;not null" json:"chat_id"`
	Role    string `gorm:"size:20;not null" json:"role"` // user | assistant | agent | system
	Content string `gorm:"type:text" json:"content"`
	// AuthorID and AuthorName identify the team member of an agent message.
	AuthorID     *string          `gorm:"type:uuid" json:"-"`
	AuthorName   string           `gorm:"size:255" json:"author_name,omitempty"`
	Sources      datatypes.JSON   `gorm:"type:jsonb" json:"sources,omitempty"`
	Feedback     string           `gorm:"size:30" json:"feedback,omitempty"`
	FeedbackNote string           `gorm:"type:text" json:"feedback_note,omitempty"`
	FeedbackAt   *time.Time       `json:"feedback_at,omitempty"`
	Attachments  []ChatAttachment `gorm:"foreignKey:MessageID" json:"attachments,omitempty"`
	CreatedAt    time.Time        `json:"created_at"`
}

// ChatAttachment is a file a student sent with a question: a screenshot or a
// document. The file stays private on disk; its extracted text is what the
// model reads (images are also sent to the model directly when it can see).
type ChatAttachment struct {
	ID            string    `gorm:"primaryKey;type:uuid;default:gen_random_uuid()" json:"id"`
	MessageID     string    `gorm:"type:uuid;index;not null" json:"message_id"`
	FileName      string    `gorm:"size:255" json:"file_name"`
	FileType      string    `gorm:"size:20" json:"file_type"` // extension, e.g. ".pdf"
	MimeType      string    `gorm:"size:100" json:"mime_type"`
	FileSize      int64     `json:"file_size"`
	StoragePath   string    `gorm:"size:500" json:"-"`
	ExtractedText string    `gorm:"type:text" json:"-"`
	CreatedAt     time.Time `json:"created_at"`
}

// PushSubscription is one browser or installed app (PWA) that receives web
// push notifications for a user. A user has one per device.
type PushSubscription struct {
	ID        string    `gorm:"primaryKey;type:uuid;default:gen_random_uuid()" json:"id"`
	UserID    string    `gorm:"type:uuid;index;not null" json:"-"`
	Endpoint  string    `gorm:"type:text;not null;uniqueIndex" json:"-"`
	P256dh    string    `gorm:"size:255;not null" json:"-"`
	Auth      string    `gorm:"size:255;not null" json:"-"`
	UserAgent string    `gorm:"size:500" json:"-"`
	CreatedAt time.Time `json:"created_at"`
	UpdatedAt time.Time `json:"updated_at"`
}
