// Command evaluate asks the assistant a list of test conversations and writes
// its answers for review. It saves no chats, bills nobody and never notifies
// the team:
//
//	evaluate --cases conversations.jsonl --output answers.jsonl
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"time"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/database"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/knowledge"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/service"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/pkg/logger"
	"github.com/joho/godotenv"
)

// testCase is a conversation: every turn is asked in order, with the
// assistant's own earlier answers as history.
type testCase struct {
	ID    string   `json:"id"`
	Turns []string `json:"turns"`
}

type answer struct {
	ID        string   `json:"id"`
	Turn      int      `json:"turn"`
	Question  string   `json:"question"`
	Answer    string   `json:"answer"`
	Escalated bool     `json:"escalated"`
	Sources   []string `json:"sources"`
	Model     string   `json:"model"`
	Tokens    int64    `json:"tokens"`
	Seconds   float64  `json:"seconds"`
	Error     string   `json:"error,omitempty"`
}

func main() {
	cases := flag.String("cases", "", "JSONL file with {id, turns}")
	output := flag.String("output", "", "JSONL file for the answers (default: standard output)")
	flag.Parse()
	if err := run(*cases, *output); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(casesPath, outputPath string) error {
	_ = godotenv.Load()
	logger.Init("development")
	defer logger.Sync()

	tests, err := readCases(casesPath)
	if err != nil {
		return err
	}
	llm, err := service.NewLLMService()
	if err != nil {
		return err
	}
	if llm.Demo() {
		return fmt.Errorf("no model key configured: there is nothing to evaluate")
	}
	embedder := knowledge.NewEmbedderFromEnv()
	db, err := database.SetupDB(embedder.Dim())
	if err != nil {
		return err
	}
	searcher := knowledge.NewSearcher(db, embedder)

	out := os.Stdout
	if outputPath != "" {
		if out, err = os.Create(outputPath); err != nil {
			return err
		}
		defer out.Close()
	}
	encoder := json.NewEncoder(out)
	encoder.SetEscapeHTML(false)
	failed := 0
	for _, test := range tests {
		var history []model.ChatMessage
		for i, question := range test.Turns {
			started := time.Now()
			p, err := service.PreviewAnswer(context.Background(), searcher, llm, history, question)
			row := answer{ID: test.ID, Turn: i + 1, Question: question, Answer: p.Answer, Escalated: p.Escalated,
				Model: llm.Model(), Tokens: p.Usage.TotalTokens, Seconds: time.Since(started).Round(100 * time.Millisecond).Seconds()}
			for _, src := range p.Sources {
				row.Sources = append(row.Sources, src.Heading)
			}
			if err != nil {
				row.Error = err.Error()
				failed++
			}
			if err := encoder.Encode(row); err != nil {
				return err
			}
			fmt.Fprintf(os.Stderr, "%s/%d %.1fs\n", test.ID, i+1, row.Seconds)
			if row.Error != "" {
				break
			}
			history = append(history,
				model.ChatMessage{Role: model.MessageRoleUser, Content: question},
				model.ChatMessage{Role: model.MessageRoleAssistant, Content: p.Answer})
		}
	}
	if failed > 0 {
		return fmt.Errorf("%d conversations failed", failed)
	}
	return nil
}

func readCases(path string) ([]testCase, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	var tests []testCase
	scanner := bufio.NewScanner(f)
	scanner.Buffer(nil, 1<<20)
	for scanner.Scan() {
		if len(scanner.Bytes()) == 0 {
			continue
		}
		var test testCase
		if err := json.Unmarshal(scanner.Bytes(), &test); err != nil {
			return nil, err
		}
		if test.ID == "" || len(test.Turns) == 0 {
			return nil, fmt.Errorf("case %d needs an id and at least one turn", len(tests)+1)
		}
		tests = append(tests, test)
	}
	return tests, scanner.Err()
}
