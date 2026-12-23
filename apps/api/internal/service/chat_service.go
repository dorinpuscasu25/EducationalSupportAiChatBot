package service

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/knowledge"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/repository"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/speech"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/pkg/logger"
	"go.uber.org/zap"
	"gorm.io/datatypes"
)

// ErrForbidden is returned when a chat does not belong to the caller.
var ErrForbidden = errors.New("forbidden")

// Source is a passage an answer relied on. Sources are stored with the answer
// for administrators; students only ever receive the answer text.
type Source struct {
	Index      int     `json:"index"`
	DocumentID string  `json:"document_id"`
	Title      string  `json:"title"`
	Category   string  `json:"category,omitempty"`
	Path       string  `json:"path,omitempty"`
	Heading    string  `json:"heading,omitempty"`
	Excerpt    string  `json:"excerpt"`
	PageStart  int     `json:"page_start,omitempty"`
	PageEnd    int     `json:"page_end,omitempty"`
	Score      float64 `json:"score"`
}

// ChatStreamEvent is a typed SSE event other than a text token.
type ChatStreamEvent struct {
	Type string `json:"-"`
	Data any    `json:"-"`
}

// ChatStreamCallbacks receive the streamed answer.
type ChatStreamCallbacks struct {
	OnChunk func(string) error
	OnEvent func(ChatStreamEvent) error
}

type ChatService struct {
	chatRepo   repository.ChatRepository
	searcher   *knowledge.Searcher
	llm        *LLMService
	billing    *BillingService
	support    *SupportService
	speech     *speech.Transcriber
	review     func() bool // answers wait for the team (admin setting)
	historyMax int
}

// ConfigureSupport connects the team inbox: escalations and team members
// answering instead of the assistant.
func (s *ChatService) ConfigureSupport(support *SupportService) { s.support = support }

// ConfigureSpeech enables voice messages.
func (s *ChatService) ConfigureSpeech(t *speech.Transcriber) { s.speech = t }

// ConfigureReview sets the switch that holds answers until the team approves.
func (s *ChatService) ConfigureReview(enabled func() bool) { s.review = enabled }

func NewChatService(chatRepo repository.ChatRepository, searcher *knowledge.Searcher, llm *LLMService, billing *BillingService) *ChatService {
	historyMax, _ := strconv.Atoi(os.Getenv("CHAT_HISTORY_MESSAGES"))
	if historyMax <= 0 {
		historyMax = 20
	}
	return &ChatService{chatRepo: chatRepo, searcher: searcher, llm: llm, billing: billing, historyMax: historyMax}
}

func (s *ChatService) ListChats(userID string) ([]model.Chat, error) {
	return s.chatRepo.ListChatsByUserID(userID)
}

// GetChat returns one of the student's chats, without the sources behind the
// answers (those are for administrators only).
func (s *ChatService) GetChat(chatID, userID string) (*model.Chat, error) {
	chat, err := s.chatRepo.GetChatWithMessages(chatID)
	if err != nil {
		return nil, err
	}
	if chat.UserID != userID {
		return nil, ErrForbidden
	}
	visible := chat.Messages[:0]
	for _, m := range chat.Messages {
		if m.Role == model.MessageRoleDraft {
			continue // not approved by the team yet
		}
		m.Sources = nil
		visible = append(visible, m)
	}
	chat.Messages = visible
	return chat, nil
}

func (s *ChatService) DeleteChat(chatID, userID string) error {
	chat, err := s.chatRepo.GetChatByID(chatID)
	if err != nil {
		return err
	}
	if chat.UserID != userID {
		return ErrForbidden
	}
	return s.chatRepo.DeleteChat(chatID)
}

var validFeedback = map[string]bool{"helpful": true, "not_helpful": true, "incorrect_source": true}

func (s *ChatService) SubmitFeedback(chatID, messageID, userID, rating, note string) (*model.ChatMessage, error) {
	if !validFeedback[rating] {
		return nil, errors.New("invalid rating")
	}
	chat, err := s.chatRepo.GetChatByID(chatID)
	if err != nil {
		return nil, err
	}
	if chat.UserID != userID {
		return nil, ErrForbidden
	}
	msg, err := s.chatRepo.GetMessageByID(messageID)
	if err != nil {
		return nil, err
	}
	if msg.ChatID != chatID || msg.Role != "assistant" {
		return nil, ErrForbidden
	}
	now := time.Now()
	if err := s.chatRepo.PatchMessage(messageID, map[string]interface{}{
		"feedback":      rating,
		"feedback_note": strings.TrimSpace(note),
		"feedback_at":   now,
	}); err != nil {
		return nil, err
	}
	updated, err := s.chatRepo.GetMessageByID(messageID)
	if err == nil {
		updated.Sources = nil
	}
	return updated, err
}

// StartChatStream creates a chat and answers its first question.
func (s *ChatService) StartChatStream(ctx context.Context, userID, content string, files []PreparedAttachment, onCreated func(chatID string), cb ChatStreamCallbacks) (*model.ChatMessage, []Source, error) {
	if err := s.billing.CheckQuota(userID); err != nil {
		discardAttachments(files)
		return nil, nil, err
	}
	content, err := s.transcribeVoice(ctx, content, files)
	if err != nil {
		discardAttachments(files)
		return nil, nil, err
	}
	chat, err := s.chatRepo.CreateChat(model.Chat{UserID: userID, Title: fallbackTitle(content), Status: model.ChatStatusAI})
	if err != nil {
		discardAttachments(files)
		return nil, nil, err
	}
	onCreated(chat.ID)
	go s.updateTitle(chat.ID, content)
	return s.answer(ctx, chat, userID, content, files, nil, cb)
}

// StreamMessage answers a follow-up question in an existing chat.
func (s *ChatService) StreamMessage(ctx context.Context, chatID, userID, content string, files []PreparedAttachment, cb ChatStreamCallbacks) (*model.ChatMessage, []Source, error) {
	chat, err := s.chatRepo.GetChatWithMessages(chatID)
	if err != nil {
		discardAttachments(files)
		return nil, nil, err
	}
	if chat.UserID != userID {
		discardAttachments(files)
		return nil, nil, ErrForbidden
	}
	// A team member is in the conversation: the message goes to them, and
	// the assistant stays silent (only a voice message is written down).
	if chat.Status == model.ChatStatusHuman {
		if content, err = s.transcribeVoice(ctx, content, files); err != nil {
			discardAttachments(files)
			return nil, nil, err
		}
		msg, err := s.saveStudentMessage(chat.ID, content, files)
		if err != nil {
			return nil, nil, err
		}
		_ = s.chatRepo.PatchChat(chat.ID, map[string]interface{}{})
		if s.support != nil {
			s.support.StudentWrote(chat, content)
		}
		return msg, nil, nil
	}
	if err := s.billing.CheckQuota(userID); err != nil {
		discardAttachments(files)
		return nil, nil, err
	}
	if content, err = s.transcribeVoice(ctx, content, files); err != nil {
		discardAttachments(files)
		return nil, nil, err
	}
	return s.answer(ctx, chat, userID, content, files, chat.Messages, cb)
}

// RequestTeam is the student asking for a person from the academy team.
func (s *ChatService) RequestTeam(chatID, userID string) (*model.Chat, error) {
	chat, err := s.chatRepo.GetChatByID(chatID)
	if err != nil {
		return nil, err
	}
	if chat.UserID != userID {
		return nil, ErrForbidden
	}
	if s.support == nil {
		return nil, errors.New("support inbox not configured")
	}
	if _, err := s.support.Escalate(chat, EscalatedByStudent); err != nil && !errors.Is(err, ErrChatNotEscalatable) {
		return nil, err
	}
	return s.GetChat(chatID, userID)
}

// saveStudentMessage stores a question and its files.
func (s *ChatService) saveStudentMessage(chatID, content string, files []PreparedAttachment) (*model.ChatMessage, error) {
	userMsg, err := s.chatRepo.AddMessage(model.ChatMessage{ChatID: chatID, Role: model.MessageRoleUser, Content: content})
	if err != nil {
		discardAttachments(files)
		return nil, err
	}
	for _, f := range files {
		f.MessageID = userMsg.ID
		saved, err := s.chatRepo.AddAttachment(f.ChatAttachment)
		if err != nil {
			discardAttachments(files)
			return nil, err
		}
		userMsg.Attachments = append(userMsg.Attachments, *saved)
	}
	return userMsg, nil
}

func (s *ChatService) answer(ctx context.Context, chat *model.Chat, userID, content string, files []PreparedAttachment, previous []model.ChatMessage, cb ChatStreamCallbacks) (*model.ChatMessage, []Source, error) {
	userMsg, err := s.saveStudentMessage(chat.ID, content, files)
	if err != nil {
		return nil, nil, err
	}
	var images []string
	for _, f := range files {
		if f.ImageDataURL != "" {
			images = append(images, f.ImageDataURL)
		}
	}

	history := s.buildHistory(previous, content+attachmentsForPrompt(content, userMsg.Attachments, maxAttachmentText), images)
	results, err := s.searcher.Search(ctx, retrievalQuery(previous, content, userMsg.Attachments))
	if err != nil {
		logger.Error("Knowledge search failed", zap.Error(err))
		results = nil
	}
	sources := toSources(results)
	// Under review the student sees nothing until the team approves, so the
	// answer must also survive them closing the page.
	review := s.support != nil && s.review != nil && s.review()
	if review {
		ctx = context.WithoutCancel(ctx)
	}

	var answer strings.Builder
	// The assistant opens an answer with escalationMarker when the team
	// should step in; the marker is never shown to the student.
	marker := &markerFilter{marker: escalationMarker}
	emit := func(text string) error {
		if text == "" {
			return nil
		}
		answer.WriteString(text)
		if review {
			return nil
		}
		return cb.OnChunk(text)
	}
	onChunk := func(token string) error { return emit(marker.Push(token)) }

	var usage LLMUsage
	if s.llm.Demo() {
		err = streamText(demoAnswer(sources, userMsg.Attachments), onChunk)
	} else {
		usage, err = s.llm.StreamChat(ctx, history, buildContext(sources), onChunk)
	}
	if flushErr := emit(marker.Flush()); err == nil {
		err = flushErr
	}
	if err != nil && answer.Len() == 0 {
		return userMsg, nil, fmt.Errorf("llm: %w", err)
	}
	escalate := marker.Found()
	final := answer.String()
	// Fallback: the marker written later in the answer than asked.
	if strings.Contains(final, escalationMarker) {
		escalate = true
		final = strings.TrimSpace(strings.ReplaceAll(final, escalationMarker, ""))
	}
	if err != nil {
		// Keep what was streamed so the student does not lose a partial answer.
		logger.Warn("LLM stream interrupted", zap.Error(err))
	}

	sourcesJSON, _ := json.Marshal(sources)
	role := model.MessageRoleAssistant
	if review {
		role = model.MessageRoleDraft
	}
	assistantMsg, saveErr := s.chatRepo.AddMessage(model.ChatMessage{
		ChatID:  chat.ID,
		Role:    role,
		Content: final,
		Sources: datatypes.JSON(sourcesJSON),
	})
	if saveErr != nil {
		return userMsg, sources, saveErr
	}
	_ = s.chatRepo.PatchChat(chat.ID, map[string]interface{}{})
	if cb.OnEvent != nil && !review {
		_ = cb.OnEvent(ChatStreamEvent{Type: "assistant_saved", Data: map[string]any{"message_id": assistantMsg.ID, "content": final}})
	}
	if escalate && s.support != nil && chat.Status == model.ChatStatusAI {
		note, err := s.support.Escalate(chat, EscalatedByAssistant)
		if err != nil && !errors.Is(err, ErrChatNotEscalatable) {
			logger.Warn("Escalation failed", zap.Error(err))
		} else if note != nil && cb.OnEvent != nil {
			_ = cb.OnEvent(ChatStreamEvent{Type: "chat_status", Data: map[string]any{"status": chat.Status, "escalation_reason": chat.EscalationReason, "message": note}})
		}
	}

	if review {
		note, err := s.support.RequestReview(chat)
		if err != nil {
			logger.Warn("Review request failed", zap.Error(err))
		} else if cb.OnEvent != nil {
			_ = cb.OnEvent(ChatStreamEvent{Type: "chat_status", Data: map[string]any{"status": chat.Status, "escalation_reason": chat.EscalationReason, "message": note}})
		}
	}

	if usage.TotalTokens == 0 && !s.llm.Demo() {
		usage = LLMUsage{
			PromptTokens:     EstimateTokens(content) + EstimateTokens(buildContext(sources)),
			CompletionTokens: EstimateTokens(answer.String()),
		}
	}
	chatID := chat.ID
	if err := s.billing.RecordUsage(userID, &chatID, s.llm.Model(), usage); err != nil {
		logger.Warn("Usage record failed", zap.Error(err))
	}
	return userMsg, sources, nil
}

// buildHistory keeps the last few turns so follow-up questions make sense.
func (s *ChatService) buildHistory(previous []model.ChatMessage, content string, images []string) []LLMMessage {
	start := 0
	if len(previous) > s.historyMax {
		start = len(previous) - s.historyMax
	}
	history := make([]LLMMessage, 0, len(previous)-start+1)
	for _, m := range previous[start:] {
		text := m.Content + attachmentsForPrompt(m.Content, m.Attachments, maxHistoryAttachment)
		if strings.TrimSpace(text) == "" {
			continue
		}
		switch m.Role {
		case model.MessageRoleSystem, model.MessageRoleDraft:
			continue
		case model.MessageRoleAgent:
			// The model only knows user/assistant turns; keep who said it.
			history = append(history, LLMMessage{Role: model.MessageRoleAssistant, Content: "[Mesaj de la " + orDefault(m.AuthorName, "echipa academiei") + ", din echipa academiei]\n" + text})
			continue
		}
		history = append(history, LLMMessage{Role: m.Role, Content: text})
	}
	return append(history, LLMMessage{Role: "user", Content: content, Images: images})
}

// Bounds of what earlier questions add to a search.
const (
	maxRetrievalTurns     = 3
	maxRetrievalTurnRunes = 300
)

// retrievalQuery adds the student's earlier messages when the new one does not
// stand on its own: a short follow-up ("și pentru modulul 2?") or the reply to
// a question the assistant (or the team) asked.
func retrievalQuery(previous []model.ChatMessage, content string, files []model.ChatAttachment) string {
	standalone := len([]rune(content)) >= 60 && !answersQuestion(previous)
	// A question about an attached screenshot or document is mostly in the
	// file: search with the start of its text too.
	question := content
	for _, f := range files {
		if text := strings.TrimSpace(f.ExtractedText); text != "" && !spokenIn(question, f) {
			content += "\n" + truncateRunes(text, 500)
			standalone = standalone || !answersQuestion(previous)
		}
	}
	if standalone {
		return content
	}
	query := content
	for i, turns := len(previous)-1, 0; i >= 0 && turns < maxRetrievalTurns; i-- {
		if previous[i].Role != model.MessageRoleUser {
			continue
		}
		query = truncateRunes(previous[i].Content, maxRetrievalTurnRunes) + "\n" + query
		turns++
		// Go further back only while the student was still answering questions.
		if !answersQuestion(previous[:i]) {
			break
		}
	}
	return query
}

// answersQuestion reports whether the last reply to the student asked something.
func answersQuestion(previous []model.ChatMessage) bool {
	for i := len(previous) - 1; i >= 0; i-- {
		switch previous[i].Role {
		case model.MessageRoleAssistant, model.MessageRoleAgent:
			return strings.Contains(previous[i].Content, "?")
		case model.MessageRoleUser:
			return false
		}
	}
	return false
}

func toSources(results []knowledge.Result) []Source {
	sources := make([]Source, 0, len(results))
	for i, r := range results {
		sources = append(sources, Source{
			Index:      i + 1,
			DocumentID: r.DocumentID,
			Title:      r.Title,
			Category:   r.Category,
			Path:       r.Path,
			Heading:    r.Heading,
			Excerpt:    r.Content,
			PageStart:  r.PageStart,
			PageEnd:    r.PageEnd,
			Score:      r.Score,
		})
	}
	return sources
}

// answerReminder closes the instructions: the model follows best what it reads
// last, and without it answers grow long and end in a chain of questions.
const answerReminder = `

## Înainte să trimiți

Recitește răspunsul ca și cum l-ai primi tu pe telefon.
- Este deja răspunsul complet? Cursanta trebuie să poată face ceva cu el fără să îți mai scrie.
- Termină cu sfatul, nu cu o întrebare. Șterge finalurile de tipul „Spune-mi, cât încasează…?”, „Ce te apasă…?”, „Tu lucrezi deja…?”. Dacă o cifră de la ea ar ajuta, spune ce să calculeze cu ea.
- Lași o singură întrebare scurtă numai dacă, fără răspunsul ei, orice sfat ar fi ghicit: mesajul este prea vag ca să știi despre ce e vorba.
- Are cel mult 120 de cuvinte, în afară de modele, mesaje și calcule cerute? Taie ce nu schimbă ce are de făcut. Preferă propozițiile în locul listelor.
- La un salut sau la „cu ce mă poți ajuta?” ajung una-trei propoziții, fără listă.`

// buildContext is appended to the system prompt: the course passages the answer
// starts from.
func buildContext(sources []Source) string {
	if len(sources) == 0 {
		return "## Informații de referință\n\nNu s-a găsit un pasaj din curs pentru acest mesaj. Pentru o întrebare de business ajută cu principiile de mai sus; nu inventa fapte despre academie." + answerReminder
	}
	var b strings.Builder
	b.WriteString("## Informații de referință\n\nInformații interne ale academiei. Folosește-le pentru răspuns, fără să le menționezi ca surse.\n")
	for _, src := range sources {
		fmt.Fprintf(&b, "\n### %s", src.Title)
		if src.Category != "" {
			fmt.Fprintf(&b, " (%s)", src.Category)
		}
		if src.PageStart > 0 {
			fmt.Fprintf(&b, ", pagina %d", src.PageStart)
		}
		if src.Heading != "" && src.Heading != src.Title {
			fmt.Fprintf(&b, "\nSecțiune: %s", src.Heading)
		}
		fmt.Fprintf(&b, "\n%s\n", src.Excerpt)
	}
	b.WriteString(answerReminder)
	return b.String()
}

func demoAnswer(sources []Source, files []model.ChatAttachment) string {
	var b strings.Builder
	b.WriteString("_Mod demonstrativ: nu este configurată o cheie pentru modelul AI, așa că afișez direct informațiile găsite._\n\n")
	for _, f := range files {
		fmt.Fprintf(&b, "Am primit fișierul **%s**", f.FileName)
		if text := strings.TrimSpace(f.ExtractedText); text != "" {
			fmt.Fprintf(&b, ". Text recunoscut:\n\n> %s\n\n", strings.ReplaceAll(truncateRunes(text, 300), "\n", " "))
		} else {
			b.WriteString(" (fără text recunoscut).\n\n")
		}
	}
	if len(sources) == 0 {
		b.WriteString("Nu am această informație. Te rog să contactezi echipa academiei.")
		return b.String()
	}
	for _, src := range sources {
		excerpt := []rune(src.Excerpt)
		if len(excerpt) > 400 {
			excerpt = append(excerpt[:400], '…')
		}
		fmt.Fprintf(&b, "%s\n\n", string(excerpt))
	}
	return b.String()
}

// discardAttachments removes stored files of a question that was not saved.
func discardAttachments(files []PreparedAttachment) {
	for _, f := range files {
		_ = os.Remove(f.StoragePath)
	}
}

// Attachment returns a file of one of the user's chats.
func (s *ChatService) Attachment(chatID, attachmentID, userID string) (*model.ChatAttachment, error) {
	chat, err := s.chatRepo.GetChatByID(chatID)
	if err != nil {
		return nil, err
	}
	if chat.UserID != userID {
		return nil, ErrForbidden
	}
	return s.chatRepo.GetAttachment(chatID, attachmentID)
}

func streamText(text string, onChunk func(string) error) error {
	words := strings.SplitAfter(text, " ")
	for _, w := range words {
		if err := onChunk(w); err != nil {
			return err
		}
	}
	return nil
}

func (s *ChatService) updateTitle(chatID, firstMessage string) {
	title, err := s.llm.GenerateTitle(firstMessage)
	if err != nil || strings.TrimSpace(title) == "" {
		return
	}
	_ = s.chatRepo.PatchChat(chatID, map[string]interface{}{"title": title})
}

// escalationMarker opens an answer the team should follow up (see
// prompts/assistant.md).
const escalationMarker = "[[ECHIPA]]"

// markerFilter strips a marker from the start of a streamed answer. Tokens
// are held back only while they could still be the start of the marker.
type markerFilter struct {
	marker  string
	pending string
	decided bool
	found   bool
	// trim drops whitespace after a stripped marker until the answer starts.
	trim bool
}

func (f *markerFilter) Push(token string) string {
	if f.trim {
		token = strings.TrimLeft(token, " \t\r\n")
		f.trim = token == ""
		return token
	}
	if f.decided {
		return token
	}
	f.pending += token
	trimmed := strings.TrimLeft(f.pending, " \t\r\n")
	if strings.HasPrefix(trimmed, f.marker) {
		f.decided, f.found = true, true
		out := strings.TrimLeft(trimmed[len(f.marker):], " \t\r\n")
		f.pending = ""
		f.trim = out == ""
		return out
	}
	if trimmed == "" || strings.HasPrefix(f.marker, trimmed) {
		return ""
	}
	f.decided = true
	out := f.pending
	f.pending = ""
	return out
}

// Flush returns what is still held back when the answer ends.
func (f *markerFilter) Flush() string {
	if f.decided {
		return ""
	}
	f.decided = true
	out := f.pending
	f.pending = ""
	if strings.TrimSpace(out) == f.marker {
		f.found = true
		return ""
	}
	return out
}

func (f *markerFilter) Found() bool { return f.found }
