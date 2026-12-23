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
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/speech"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/pkg/logger"
	"go.uber.org/zap"
)

// DefaultFileQuestion is asked when a student sends files without text.
const DefaultFileQuestion = "Uită-te la fișierele atașate și ajută-mă cu ele."

// spokenIn reports a voice message whose transcript is the message's text.
func spokenIn(content string, a model.ChatAttachment) bool {
	return speech.IsAudio(a.FileType) && a.ExtractedText != "" && strings.Contains(content, a.ExtractedText)
}

// transcribeVoice turns the voice messages among files into text. Sent without
// written text, what the student said becomes the question itself, so search,
// history, titles and the team inbox work as for a typed one.
func (s *ChatService) transcribeVoice(ctx context.Context, content string, files []PreparedAttachment) (string, error) {
	var spoken []string
	for i := range files {
		if !speech.IsAudio(files[i].FileType) {
			continue
		}
		data, err := os.ReadFile(files[i].StoragePath)
		if err != nil {
			return "", err
		}
		text, err := s.speech.Transcribe(ctx, files[i].FileName, data)
		if err != nil {
			return "", voiceError(err)
		}
		files[i].ExtractedText = truncateRunes(text, maxAttachmentText)
		spoken = append(spoken, files[i].ExtractedText)
	}
	if len(spoken) > 0 && content == DefaultFileQuestion {
		return strings.Join(spoken, "\n\n"), nil
	}
	return content, nil
}

// voiceError is what the person who recorded can do about a failure.
func voiceError(err error) error {
	switch {
	case errors.Is(err, speech.ErrNoSpeech):
		return attachmentErr("Nu am înțeles nimic din înregistrare. Încearcă din nou, mai aproape de microfon.")
	case errors.Is(err, speech.ErrDisabled):
		return attachmentErr("Mesajele vocale nu sunt disponibile acum. Scrie mesajul.")
	}
	logger.Warn("Transcription failed", zap.Error(err))
	return attachmentErr("Nu am putut asculta înregistrarea. Încearcă din nou sau scrie mesajul.")
}

// readRecording validates an uploaded recording that is not kept.
func readRecording(fh *multipart.FileHeader, limit int64) ([]byte, error) {
	name := filepath.Base(fh.Filename)
	ext := strings.ToLower(filepath.Ext(name))
	if !speech.IsAudio(ext) {
		return nil, attachmentErr("„%s” nu este o înregistrare acceptată. Folosește M4A, MP3, OGG, WAV sau WebM.", name)
	}
	if fh.Size <= 0 || fh.Size > limit {
		return nil, attachmentErr("Înregistrarea „%s” este goală sau depășește %d MB.", name, limit>>20)
	}
	f, err := fh.Open()
	if err != nil {
		return nil, err
	}
	defer f.Close()
	data, err := io.ReadAll(io.LimitReader(f, limit+1))
	if err != nil || int64(len(data)) > limit || !speech.ValidContent(ext, data) {
		return nil, attachmentErr("Înregistrarea „%s” nu poate fi citită.", name)
	}
	return data, nil
}
