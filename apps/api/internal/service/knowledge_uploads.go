package service

import (
	"context"
	"errors"
	"io"
	"mime/multipart"
	"os"
	"path/filepath"
	"strings"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/knowledge"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/speech"
)

// MaxKnowledgeUploadBytes bounds one course material added in the app.
const MaxKnowledgeUploadBytes = speech.MaxBytes

// ApprovedAnswersCategory groups the answers saved from the team inbox. The
// assistant's prompt gives them priority over older course passages.
const ApprovedAnswersCategory = "Răspunsuri aprobate de echipă"

// KnowledgeUploads adds materials to the knowledge base from the app:
// documents, recordings and answers the team approved.
type KnowledgeUploads struct {
	indexer *knowledge.Indexer
	speech  *speech.Transcriber
}

func NewKnowledgeUploads(indexer *knowledge.Indexer, transcriber *speech.Transcriber) *KnowledgeUploads {
	return &KnowledgeUploads{indexer: indexer, speech: transcriber}
}

// AddFile reads (or listens to) one file and indexes its text. The file itself
// is not kept.
func (k *KnowledgeUploads) AddFile(ctx context.Context, fh *multipart.FileHeader, title, category, actorID string) (*model.KnowledgeDocument, error) {
	name := filepath.Base(fh.Filename)
	ext := strings.ToLower(filepath.Ext(name))
	if title = strings.TrimSpace(title); title == "" {
		title = strings.TrimSuffix(name, filepath.Ext(name))
	}
	up := knowledge.Upload{
		Title: title, Category: orDefault(strings.TrimSpace(category), "Adăugate din admin"),
		FileType: strings.TrimPrefix(ext, "."), Size: fh.Size, ActorID: actorID,
	}
	if speech.IsAudio(ext) {
		data, err := readRecording(fh, MaxKnowledgeUploadBytes)
		if err != nil {
			return nil, err
		}
		text, err := k.speech.Transcribe(ctx, name, data)
		if err != nil {
			return nil, voiceError(err)
		}
		up.Blocks = []knowledge.Block{{Text: text}}
		return k.indexer.AddUpload(ctx, up)
	}
	if !knowledge.SupportedExtensions[ext] {
		return nil, attachmentErr("Tip de fișier neacceptat pentru „%s”. Folosește PDF, DOCX, PPTX, TXT, MD sau o înregistrare audio.", name)
	}
	if fh.Size <= 0 || fh.Size > MaxKnowledgeUploadBytes {
		return nil, attachmentErr("Fișierul „%s” este gol sau depășește %d MB.", name, MaxKnowledgeUploadBytes>>20)
	}
	f, err := fh.Open()
	if err != nil {
		return nil, err
	}
	defer f.Close()
	data, err := io.ReadAll(f)
	if err != nil {
		return nil, err
	}
	if !validAttachmentContent(ext, data) {
		return nil, attachmentErr("Conținutul fișierului „%s” nu corespunde extensiei.", name)
	}
	tmp, err := os.CreateTemp("", "material-*"+ext)
	if err != nil {
		return nil, err
	}
	defer os.Remove(tmp.Name())
	_, err = tmp.Write(data)
	if closeErr := tmp.Close(); err == nil {
		err = closeErr
	}
	if err != nil {
		return nil, err
	}
	if up.Blocks, err = knowledge.Extract(ctx, tmp.Name()); err != nil {
		if errors.Is(err, knowledge.ErrNoText) {
			return nil, err
		}
		return nil, attachmentErr("Nu am putut citi textul din „%s”.", name)
	}
	return k.indexer.AddUpload(ctx, up)
}

// AddAnswer saves a question with the answer the team stands behind.
func (k *KnowledgeUploads) AddAnswer(ctx context.Context, question, answer, actorID string) (*model.KnowledgeDocument, error) {
	question, answer = strings.TrimSpace(question), strings.TrimSpace(answer)
	if question == "" || answer == "" {
		return nil, errors.New("question and answer are required")
	}
	if len([]rune(question)) > maxAgentMessageLength || len([]rune(answer)) > maxAgentMessageLength {
		return nil, errors.New("message_too_long")
	}
	return k.indexer.AddUpload(ctx, knowledge.Upload{
		Title: truncateRunes(strings.Join(strings.Fields(question), " "), 120), Category: ApprovedAnswersCategory, FileType: "text",
		Size: int64(len(question) + len(answer)), ActorID: actorID,
		Blocks: []knowledge.Block{{Text: "Întrebare: " + question}, {Text: "Răspuns: " + answer}},
	})
}
