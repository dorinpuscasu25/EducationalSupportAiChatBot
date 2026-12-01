package service

import (
	"strings"
	"testing"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
)

func streamThrough(tokens ...string) (string, bool) {
	f := &markerFilter{marker: escalationMarker}
	var out strings.Builder
	for _, t := range tokens {
		out.WriteString(f.Push(t))
	}
	out.WriteString(f.Flush())
	return out.String(), f.Found()
}

func TestMarkerFilterStripsSplitMarker(t *testing.T) {
	out, found := streamThrough("\n[[", "ECH", "IPA]]", " Am anunțat", " echipa.")
	if !found || out != "Am anunțat echipa." {
		t.Fatalf("got %q found=%v", out, found)
	}
}

func TestMarkerFilterPassesOrdinaryAnswer(t *testing.T) {
	out, found := streamThrough("[", "1] Modulul 2", " este Mindset.")
	if found || out != "[1] Modulul 2 este Mindset." {
		t.Fatalf("got %q found=%v", out, found)
	}
	out, found = streamThrough("Bună", "!")
	if found || out != "Bună!" {
		t.Fatalf("got %q found=%v", out, found)
	}
}

func TestMarkerFilterHandlesShortAnswers(t *testing.T) {
	if out, found := streamThrough("[["); found || out != "[[" {
		t.Fatalf("got %q found=%v", out, found)
	}
	if out, found := streamThrough("[[ECHIPA]]"); !found || out != "" {
		t.Fatalf("got %q found=%v", out, found)
	}
}

func TestHistoryKeepsTeamMessagesAndSkipsSystemNotes(t *testing.T) {
	s := &ChatService{historyMax: 10}
	history := s.buildHistory([]model.ChatMessage{
		{Role: model.MessageRoleUser, Content: "Până când predau tema?"},
		{Role: model.MessageRoleSystem, Content: msgTeamNotified},
		{Role: model.MessageRoleAgent, AuthorName: "Florentina D.", Content: "Pentru fluxul tău: vineri."},
	}, "Mulțumesc!", nil)
	if len(history) != 3 {
		t.Fatalf("want 3 turns, got %d: %+v", len(history), history)
	}
	agent := history[1]
	if agent.Role != model.MessageRoleAssistant || !strings.Contains(agent.Content, "Florentina D.") || !strings.Contains(agent.Content, "vineri") {
		t.Fatalf("agent turn: %+v", agent)
	}
}

func TestStaffRoles(t *testing.T) {
	for role, staff := range map[string]bool{model.RoleAdmin: true, model.RoleSupport: true, model.RoleUser: false} {
		if (&model.User{Role: role}).IsStaff() != staff {
			t.Fatalf("%s staff=%v", role, !staff)
		}
	}
	if (&model.User{}).DisplayName() != "Echipa academiei" {
		t.Fatal("empty name fallback")
	}
}

func TestPushDisabledWithoutKeys(t *testing.T) {
	t.Setenv("VAPID_PUBLIC_KEY", "")
	t.Setenv("VAPID_PRIVATE_KEY", "")
	p := NewPushService(nil)
	if p.Enabled() || p.PublicKey() != "" {
		t.Fatal("push must be off without VAPID keys")
	}
	p.NotifyUsers([]string{"u1"}, PushMessage{Title: "x"}) // no database touched
}
