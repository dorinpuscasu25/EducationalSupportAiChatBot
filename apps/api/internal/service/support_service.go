package service

import (
	"errors"
	"fmt"
	"os"
	"strings"
	"time"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/repository"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/speech"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/pkg/logger"
	"go.uber.org/zap"
	"gorm.io/gorm"
)

// Escalation reasons stored on the chat.
const (
	EscalatedByStudent   = "student"
	EscalatedByAssistant = "assistant"
	// EscalatedForReview: nothing is wrong, an answer waits for approval.
	EscalatedForReview = "review"
)

// Texts the student sees as system messages in the conversation.
const (
	msgTeamNotified = "Am anunțat echipa academiei. Un coleg va intra în conversație cât mai curând; vei primi o notificare când îți răspunde."
	msgInReview     = "Am primit întrebarea. Echipa verifică răspunsul, iar tu îl primești aici cât mai curând."
	msgAgentJoined  = "%s s-a conectat la conversație."
	msgAgentLeft    = "%s s-a deconectat. Acum discuți din nou cu Asistentul AI."
	msgRequestEnded = "Cererea către echipă a fost închisă. Acum discuți din nou cu Asistentul AI."
)

// maxAgentMessageLength bounds one message from the team (characters).
const maxAgentMessageLength = 8000

var ErrChatNotEscalatable = errors.New("chat already with the team")

// SupportService is the human side of a conversation: escalation to the
// academy team, the team's inbox, and team members joining a chat.
type SupportService struct {
	db       *gorm.DB
	chatRepo repository.ChatRepository
	push     *PushService
	email    *EmailService
	llm      *LLMService
	speech   *speech.Transcriber
}

func NewSupportService(db *gorm.DB, chatRepo repository.ChatRepository, push *PushService, email *EmailService) *SupportService {
	return &SupportService{db: db, chatRepo: chatRepo, push: push, email: email}
}

// Escalate asks the team to step in. Only a chat the assistant is handling
// can be escalated; the team is notified once per request.
func (s *SupportService) Escalate(chat *model.Chat, reason string) (*model.ChatMessage, error) {
	now := time.Now()
	res := s.db.Model(&model.Chat{}).
		Where("id = ? AND (status = ? OR (status = ? AND escalation_reason = ?))", chat.ID, model.ChatStatusAI, model.ChatStatusWaiting, EscalatedForReview).
		Updates(map[string]any{"status": model.ChatStatusWaiting, "escalated_at": now, "escalation_reason": reason, "updated_at": now})
	if res.Error != nil {
		return nil, res.Error
	}
	if res.RowsAffected == 0 {
		return nil, ErrChatNotEscalatable
	}
	chat.Status, chat.EscalatedAt, chat.EscalationReason = model.ChatStatusWaiting, &now, reason
	note, err := s.chatRepo.AddMessage(model.ChatMessage{ChatID: chat.ID, Role: model.MessageRoleSystem, Content: msgTeamNotified})
	if err != nil {
		return nil, err
	}
	s.notifyStaff(chat)
	return note, nil
}

func (s *SupportService) notifyStaff(chat *model.Chat) {
	var student model.User
	if err := s.db.First(&student, "id = ?", chat.UserID).Error; err != nil {
		logger.Warn("Escalation: student lookup failed", zap.Error(err))
		return
	}
	var staff []model.User
	if err := s.db.Where("role IN ? AND status = ?", []string{model.RoleAdmin, model.RoleSupport}, model.StatusActive).
		Find(&staff).Error; err != nil {
		logger.Warn("Escalation: staff lookup failed", zap.Error(err))
		return
	}
	question := s.lastStudentQuestion(chat.ID)
	ids := make([]string, 0, len(staff))
	for _, member := range staff {
		ids = append(ids, member.ID)
	}
	s.push.NotifyUsers(ids, PushMessage{
		Title: student.DisplayName() + " are nevoie de ajutor",
		Body:  orDefault(truncateRunes(question, 160), "Un cursant a cerut ajutorul echipei."),
		URL:   "/support?chatId=" + chat.ID,
		Tag:   "support-" + chat.ID,
	})
	if os.Getenv("SUPPORT_EMAIL_NOTIFICATIONS") == "false" || s.email == nil {
		return
	}
	link := strings.TrimRight(os.Getenv("APP_PUBLIC_URL"), "/") + "/support?chatId=" + chat.ID
	go func() {
		for _, member := range staff {
			if err := s.email.SendSupportRequest(member.Email, member.FirstName, student.DisplayName(), question, link); err != nil {
				logger.Warn("Escalation email failed", zap.Error(err))
			}
		}
	}()
}

func (s *SupportService) lastStudentQuestion(chatID string) string {
	var msg model.ChatMessage
	if err := s.db.Where("chat_id = ? AND role = ?", chatID, model.MessageRoleUser).
		Order("created_at DESC").First(&msg).Error; err != nil {
		return ""
	}
	return msg.Content
}

// StudentWrote tells the team member in the conversation about a new message.
func (s *SupportService) StudentWrote(chat *model.Chat, content string) {
	if chat.AgentID == nil {
		return
	}
	var student model.User
	name := "Cursantul"
	if err := s.db.First(&student, "id = ?", chat.UserID).Error; err == nil {
		name = student.DisplayName()
	}
	s.push.NotifyUsers([]string{*chat.AgentID}, PushMessage{
		Title: name + " ți-a scris",
		Body:  truncateRunes(content, 160),
		URL:   "/support?chatId=" + chat.ID,
		Tag:   "support-" + chat.ID,
	})
}

// InboxStudent is the student of an inbox conversation.
type InboxStudent struct {
	ID        string `json:"id"`
	FirstName string `json:"first_name"`
	LastName  string `json:"last_name"`
	Email     string `json:"email"`
}

// InboxLastMessage previews a conversation's latest message.
type InboxLastMessage struct {
	Role       string    `json:"role"`
	Content    string    `json:"content"`
	AuthorName string    `json:"author_name,omitempty"`
	CreatedAt  time.Time `json:"created_at"`
}

// InboxItem is one conversation in the team's inbox.
type InboxItem struct {
	ID               string            `json:"id"`
	Title            string            `json:"title"`
	Status           string            `json:"status"`
	AgentName        string            `json:"agent_name,omitempty"`
	Mine             bool              `json:"mine"`
	EscalatedAt      *time.Time        `json:"escalated_at,omitempty"`
	EscalationReason string            `json:"escalation_reason,omitempty"`
	UpdatedAt        time.Time         `json:"updated_at"`
	Student          InboxStudent      `json:"student"`
	LastMessage      *InboxLastMessage `json:"last_message,omitempty"`
}

// Inbox filters.
const (
	InboxWaiting = "waiting" // asked for the team, nobody joined yet
	InboxActive  = "active"  // a team member is in the conversation
	InboxMine    = "mine"    // the caller is in the conversation
	InboxAll     = "all"     // every recent conversation
)

const inboxLimit = 200

// Inbox lists conversations for the team: the ones waiting first (oldest
// request first), then the rest by latest activity.
func (s *SupportService) Inbox(agentID, filter, search string) ([]InboxItem, error) {
	type row struct {
		model.Chat
		StudentFirstName string
		StudentLastName  string
		StudentEmail     string
	}
	q := s.db.Table("chats").
		Select("chats.*, users.first_name AS student_first_name, users.last_name AS student_last_name, users.email AS student_email").
		Joins("JOIN users ON users.id = chats.user_id").
		Where("chats.deleted_at IS NULL")
	switch filter {
	case InboxWaiting:
		q = q.Where("chats.status = ?", model.ChatStatusWaiting)
	case InboxActive:
		q = q.Where("chats.status = ?", model.ChatStatusHuman)
	case InboxMine:
		q = q.Where("chats.status = ? AND chats.agent_id = ?", model.ChatStatusHuman, agentID)
	}
	if search = strings.TrimSpace(search); search != "" {
		like := "%" + strings.ToLower(search) + "%"
		q = q.Where("lower(users.first_name || ' ' || users.last_name) LIKE ? OR lower(users.email) LIKE ? OR lower(chats.title) LIKE ?", like, like, like)
	}
	var rows []row
	if err := q.Order("CASE WHEN chats.status = 'waiting' THEN 0 WHEN chats.status = 'human' THEN 1 ELSE 2 END").
		Order("CASE WHEN chats.status = 'waiting' THEN chats.escalated_at END ASC").
		Order("chats.updated_at DESC").
		Limit(inboxLimit).
		Scan(&rows).Error; err != nil {
		return nil, err
	}

	ids := make([]string, 0, len(rows))
	for _, r := range rows {
		ids = append(ids, r.ID)
	}
	// The preview is the latest real message, not a "X joined" note.
	last := map[string]InboxLastMessage{}
	if len(ids) > 0 {
		var msgs []struct {
			ChatID string
			InboxLastMessage
		}
		if err := s.db.Raw(`SELECT DISTINCT ON (chat_id) chat_id, role, content, author_name, created_at
			FROM chat_messages WHERE chat_id IN ? AND role <> ? ORDER BY chat_id, created_at DESC`, ids, model.MessageRoleSystem).
			Scan(&msgs).Error; err != nil {
			return nil, err
		}
		for _, m := range msgs {
			m.Content = truncateRunes(m.Content, 160)
			last[m.ChatID] = m.InboxLastMessage
		}
	}

	items := make([]InboxItem, 0, len(rows))
	for _, r := range rows {
		item := InboxItem{
			ID: r.ID, Title: r.Title, Status: r.Status, AgentName: r.AgentName,
			Mine:        r.AgentID != nil && *r.AgentID == agentID,
			EscalatedAt: r.EscalatedAt, EscalationReason: r.EscalationReason, UpdatedAt: r.UpdatedAt,
			Student: InboxStudent{ID: r.UserID, FirstName: r.StudentFirstName, LastName: r.StudentLastName, Email: r.StudentEmail},
		}
		if m, ok := last[r.ID]; ok {
			item.LastMessage = &m
		}
		items = append(items, item)
	}
	return items, nil
}

// InboxSummary counts what needs the team, for the navigation badge.
type InboxSummary struct {
	Waiting int64 `json:"waiting"`
	Mine    int64 `json:"mine"`
}

func (s *SupportService) Summary(agentID string) (InboxSummary, error) {
	var summary InboxSummary
	base := func() *gorm.DB { return s.db.Model(&model.Chat{}).Where("deleted_at IS NULL") }
	if err := base().Where("status = ?", model.ChatStatusWaiting).Count(&summary.Waiting).Error; err != nil {
		return summary, err
	}
	err := base().Where("status = ? AND agent_id = ?", model.ChatStatusHuman, agentID).Count(&summary.Mine).Error
	return summary, err
}

// SupportConversation is a conversation as the team sees it: with the
// student and with the sources behind the assistant's answers.
type SupportConversation struct {
	*model.Chat
	Mine    bool         `json:"mine"`
	Student InboxStudent `json:"student"`
}

func (s *SupportService) Conversation(chatID, agentID string) (*SupportConversation, error) {
	chat, err := s.chatRepo.GetChatWithMessages(chatID)
	if err != nil {
		return nil, err
	}
	if chat.DeletedAt.Valid {
		return nil, gorm.ErrRecordNotFound
	}
	var student model.User
	if err := s.db.Unscoped().First(&student, "id = ?", chat.UserID).Error; err != nil {
		return nil, err
	}
	return &SupportConversation{
		Chat:    chat,
		Mine:    chat.AgentID != nil && *chat.AgentID == agentID,
		Student: InboxStudent{ID: student.ID, FirstName: student.FirstName, LastName: student.LastName, Email: student.Email},
	}, nil
}

// Join puts a team member in the conversation: from now on the assistant is
// silent and the student talks with them. Taking over from a colleague is
// allowed (the student sees who joined).
func (s *SupportService) Join(chatID string, agent *model.User) error {
	chat, err := s.chatRepo.GetChatByID(chatID)
	if err != nil {
		return err
	}
	if chat.Status == model.ChatStatusHuman && chat.AgentID != nil && *chat.AgentID == agent.ID {
		return nil
	}
	name := agent.DisplayName()
	if err := s.chatRepo.PatchChat(chatID, map[string]any{
		"status": model.ChatStatusHuman, "agent_id": agent.ID, "agent_name": name,
	}); err != nil {
		return err
	}
	if _, err := s.chatRepo.AddMessage(model.ChatMessage{ChatID: chatID, Role: model.MessageRoleSystem, Content: fmt.Sprintf(msgAgentJoined, name)}); err != nil {
		return err
	}
	s.push.NotifyUsers([]string{chat.UserID}, PushMessage{
		Title: name + " s-a conectat",
		Body:  "Un coleg din echipa academiei îți răspunde în conversație.",
		URL:   "/sessions?chatId=" + chatID,
		Tag:   "chat-" + chatID,
	})
	return nil
}

// Send writes a team member's message to the student, joining the
// conversation first if needed.
func (s *SupportService) Send(chatID string, agent *model.User, content string) (*model.ChatMessage, error) {
	content = strings.TrimSpace(content)
	if content == "" {
		return nil, errors.New("content is required")
	}
	if len([]rune(content)) > maxAgentMessageLength {
		return nil, errors.New("invalid content: message_too_long")
	}
	if err := s.Join(chatID, agent); err != nil {
		return nil, err
	}
	// Their own words replace the answers that were waiting for approval.
	if err := s.dropDrafts(chatID); err != nil {
		return nil, err
	}
	agentID := agent.ID
	msg, err := s.chatRepo.AddMessage(model.ChatMessage{
		ChatID: chatID, Role: model.MessageRoleAgent, Content: content,
		AuthorID: &agentID, AuthorName: agent.DisplayName(),
	})
	if err != nil {
		return nil, err
	}
	_ = s.chatRepo.PatchChat(chatID, map[string]any{})
	chat, err := s.chatRepo.GetChatByID(chatID)
	if err == nil {
		s.push.NotifyUsers([]string{chat.UserID}, PushMessage{
			Title: agent.DisplayName() + " ți-a răspuns",
			Body:  truncateRunes(content, 160),
			URL:   "/sessions?chatId=" + chatID,
			Tag:   "chat-" + chatID,
		})
	}
	return msg, nil
}

// Leave hands the conversation back to the assistant. It also closes a
// request nobody joined (the team handled it elsewhere).
func (s *SupportService) Leave(chatID string, agent *model.User) error {
	chat, err := s.chatRepo.GetChatByID(chatID)
	if err != nil {
		return err
	}
	if chat.Status == model.ChatStatusAI {
		return nil
	}
	note := msgRequestEnded
	if chat.Status == model.ChatStatusHuman {
		note = fmt.Sprintf(msgAgentLeft, orDefault(chat.AgentName, agent.DisplayName()))
	}
	if err := s.dropDrafts(chatID); err != nil {
		return err
	}
	if err := s.db.Model(&model.Chat{}).Where("id = ?", chatID).Updates(map[string]any{
		"status": model.ChatStatusAI, "agent_id": nil, "agent_name": "", "updated_at": time.Now(),
	}).Error; err != nil {
		return err
	}
	_, err = s.chatRepo.AddMessage(model.ChatMessage{ChatID: chatID, Role: model.MessageRoleSystem, Content: note})
	return err
}

// Attachment returns a file of any conversation, for the team.
func (s *SupportService) Attachment(chatID, attachmentID string) (*model.ChatAttachment, error) {
	return s.chatRepo.GetAttachment(chatID, attachmentID)
}
