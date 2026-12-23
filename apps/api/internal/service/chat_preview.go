package service

import (
	"context"
	"strings"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/knowledge"
)

// Preview is an answer produced without saving, billing or notifying anyone.
type Preview struct {
	Answer    string
	Escalated bool
	Sources   []Source
	Usage     LLMUsage
}

// PreviewAnswer runs the same search, prompt and escalation parsing as a real
// chat. The evaluation command uses it, so a test measures what students get.
func PreviewAnswer(ctx context.Context, searcher *knowledge.Searcher, llm *LLMService, previous []model.ChatMessage, content string) (Preview, error) {
	s := NewChatService(nil, searcher, llm, nil)
	results, err := searcher.Search(ctx, retrievalQuery(previous, content, nil))
	if err != nil {
		return Preview{}, err
	}
	p := Preview{Sources: toSources(results)}
	var raw strings.Builder
	p.Usage, err = llm.StreamChat(ctx, s.buildHistory(previous, content, nil), buildContext(p.Sources), func(token string) error {
		raw.WriteString(token)
		return nil
	})
	p.Escalated = strings.Contains(raw.String(), escalationMarker)
	p.Answer = strings.TrimSpace(strings.ReplaceAll(raw.String(), escalationMarker, ""))
	return p, err
}
