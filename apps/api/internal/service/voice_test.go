package service

import (
	"context"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/speech"
)

func voiceFile(t *testing.T) PreparedAttachment {
	t.Helper()
	path := filepath.Join(t.TempDir(), "a.webm")
	if err := os.WriteFile(path, []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	return PreparedAttachment{ChatAttachment: model.ChatAttachment{FileName: "mesaj-vocal.webm", FileType: ".webm", StoragePath: path}}
}

func TestVoiceMessageBecomesTheQuestion(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte(`{"text":"Cum calculez comisionul?"}`))
	}))
	defer server.Close()
	t.Setenv("TRANSCRIBE_API_URL", server.URL)
	t.Setenv("TRANSCRIBE_API_KEY", "test")
	s := &ChatService{speech: speech.NewFromEnv(), historyMax: 10}

	files := []PreparedAttachment{voiceFile(t)}
	content, err := s.transcribeVoice(context.Background(), DefaultFileQuestion, files)
	if err != nil || content != "Cum calculez comisionul?" {
		t.Fatalf("got %q %v", content, err)
	}
	atts := []model.ChatAttachment{files[0].ChatAttachment}
	if extra := attachmentsForPrompt(content, atts, 1000); extra != "" {
		t.Fatalf("the transcript is repeated: %q", extra)
	}
	if q := retrievalQuery(nil, content, atts); strings.Count(q, "comisionul") != 1 {
		t.Fatalf("query: %q", q)
	}

	// With written text the recording stays an attachment of the question.
	content, err = s.transcribeVoice(context.Background(), "Ascultă ce mi-a zis", files)
	if err != nil || content != "Ascultă ce mi-a zis" {
		t.Fatalf("got %q %v", content, err)
	}
	if extra := attachmentsForPrompt(content, atts, 1000); !strings.Contains(extra, "Cum calculez comisionul?") {
		t.Fatalf("transcript missing: %q", extra)
	}
}

func TestVoiceMessageWithoutKeyExplainsWhatToDo(t *testing.T) {
	s := &ChatService{}
	_, err := s.transcribeVoice(context.Background(), DefaultFileQuestion, []PreparedAttachment{voiceFile(t)})
	if _, ok := err.(ErrAttachment); !ok || !strings.Contains(err.Error(), "Scrie mesajul") {
		t.Fatalf("got %v", err)
	}
}

func TestDraftsStayOutOfTheConversation(t *testing.T) {
	s := &ChatService{historyMax: 10}
	history := s.buildHistory([]model.ChatMessage{
		{Role: model.MessageRoleUser, Content: "Întrebare"},
		{Role: model.MessageRoleDraft, Content: "Răspuns neaprobat"},
	}, "Alta", nil)
	if len(history) != 2 {
		t.Fatalf("history: %+v", history)
	}
	input := dictationInput([]model.ChatMessage{{Role: model.MessageRoleUser, Content: "Întrebare"}, {Role: model.MessageRoleDraft, Content: "Neaprobat"}}, "Spune-i că da")
	if strings.Contains(input, "Neaprobat") || !strings.Contains(input, "Cursanta: Întrebare") || !strings.Contains(input, "Spune-i că da") {
		t.Fatalf("input: %s", input)
	}
}
