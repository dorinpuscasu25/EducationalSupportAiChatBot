package service

import (
	"strings"
	"testing"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
)

func turn(role, content string) model.ChatMessage {
	return model.ChatMessage{Role: role, Content: content}
}

func TestRetrievalQuery(t *testing.T) {
	long := "Am o angajată care încasează puțin și vrea un salariu mai mare, cum procedez?"
	reply := "Încasează cam 9000 de lei pe lună și o plătesc cu salariu fix plus un procent mic."
	asked := []model.ChatMessage{turn(model.MessageRoleUser, long), turn(model.MessageRoleAssistant, "Cât încasează?")}
	told := []model.ChatMessage{turn(model.MessageRoleUser, long), turn(model.MessageRoleAssistant, "Fă tabelul.")}

	if got := retrievalQuery(told, reply, nil); got != reply {
		t.Errorf("a standalone question must be searched alone, got %q", got)
	}
	if got := retrievalQuery(asked, reply, nil); got != long+"\n"+reply {
		t.Errorf("a reply to a question needs the original topic, got %q", got)
	}
	if got := retrievalQuery(told, "și la junior?", nil); got != long+"\nși la junior?" {
		t.Errorf("a short follow-up needs the previous question, got %q", got)
	}

	chain := append(append([]model.ChatMessage{}, asked...),
		turn(model.MessageRoleUser, "9000"), turn(model.MessageRoleAssistant, "Cum o plătești?"),
		turn(model.MessageRoleSystem, "Am anunțat echipa."))
	if got := retrievalQuery(chain, "fix", nil); got != long+"\n9000\nfix" {
		t.Errorf("a chain of replies must reach the original question, got %q", got)
	}

	file := []model.ChatAttachment{{ExtractedText: "Tabel cost instrumentar"}}
	if got := retrievalQuery(asked, "asta", file); !strings.Contains(got, long) || !strings.Contains(got, "instrumentar") {
		t.Errorf("a file sent as a reply keeps the topic, got %q", got)
	}
}
