// Package speech turns recorded audio into text through an OpenAI-compatible
// transcription API.
package speech

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime/multipart"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// MaxBytes is the largest recording the provider accepts.
const MaxBytes = 25 << 20

var (
	// ErrDisabled means no transcription key is configured.
	ErrDisabled = errors.New("transcription_disabled")
	// ErrNoSpeech means nothing could be understood in the recording.
	ErrNoSpeech = errors.New("no_speech")
)

// mimeTypes lists the accepted recordings: what browsers record (webm, m4a)
// and what Telegram, WhatsApp and phones save.
var mimeTypes = map[string]string{
	".webm": "audio/webm",
	".m4a":  "audio/mp4",
	".mp3":  "audio/mpeg",
	".ogg":  "audio/ogg",
	".oga":  "audio/ogg",
	".opus": "audio/ogg",
	".wav":  "audio/wav",
}

// MimeType returns the type of an accepted audio extension, or "".
func MimeType(ext string) string { return mimeTypes[strings.ToLower(ext)] }

// IsAudio reports whether the extension is an accepted recording.
func IsAudio(ext string) bool { return MimeType(ext) != "" }

// ValidContent checks that the first bytes match the extension.
func ValidContent(ext string, data []byte) bool {
	switch strings.ToLower(ext) {
	case ".webm":
		return bytes.HasPrefix(data, []byte{0x1a, 0x45, 0xdf, 0xa3})
	case ".m4a":
		return len(data) > 12 && string(data[4:8]) == "ftyp"
	case ".mp3":
		return bytes.HasPrefix(data, []byte("ID3")) || (len(data) > 2 && data[0] == 0xff && data[1]&0xe0 == 0xe0)
	case ".ogg", ".oga", ".opus":
		return bytes.HasPrefix(data, []byte("OggS"))
	case ".wav":
		return len(data) > 12 && string(data[:4]) == "RIFF" && string(data[8:12]) == "WAVE"
	}
	return false
}

// Transcriber calls POST /audio/transcriptions.
type Transcriber struct {
	baseURL string
	apiKey  string
	model   string
	client  *http.Client
}

// NewFromEnv uses the chat provider's key unless TRANSCRIBE_API_KEY and
// TRANSCRIBE_API_URL point elsewhere.
func NewFromEnv() *Transcriber {
	first := func(values ...string) string {
		for _, v := range values {
			if v != "" {
				return v
			}
		}
		return ""
	}
	return &Transcriber{
		baseURL: strings.TrimRight(first(os.Getenv("TRANSCRIBE_API_URL"), os.Getenv("OPENAI_API_BASE_URL"), "https://api.openai.com/v1"), "/"),
		apiKey:  first(os.Getenv("TRANSCRIBE_API_KEY"), os.Getenv("OPENAI_API_KEY")),
		model:   first(os.Getenv("TRANSCRIBE_MODEL"), "gpt-transcribe"),
		client:  &http.Client{Timeout: 4 * time.Minute},
	}
}

func (t *Transcriber) Enabled() bool { return t != nil && t.apiKey != "" }

const transcriptionContext = "Discuție în română despre un salon de beauty: programul Beauty Business al Lorei Zagon, P&L, comisioane, manichiură, cliente, angajate."

// Transcribe returns the text of a recording. name only provides the format.
func (t *Transcriber) Transcribe(ctx context.Context, name string, data []byte) (string, error) {
	if !t.Enabled() {
		return "", ErrDisabled
	}
	ext := strings.ToLower(filepath.Ext(name))
	if ext == ".opus" || ext == ".oga" {
		ext = ".ogg" // same container; the provider only knows this name
	}
	var body bytes.Buffer
	form := multipart.NewWriter(&body)
	_ = form.WriteField("model", t.model)
	_ = form.WriteField("prompt", transcriptionContext)
	// Newer models take a list of languages, the others exactly one.
	if t.model == "gpt-transcribe" {
		_ = form.WriteField("languages[]", "ro")
	} else {
		_ = form.WriteField("language", "ro")
	}
	part, err := form.CreateFormFile("file", "audio"+ext)
	if err != nil {
		return "", err
	}
	if _, err := part.Write(data); err != nil {
		return "", err
	}
	if err := form.Close(); err != nil {
		return "", err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, t.baseURL+"/audio/transcriptions", &body)
	if err != nil {
		return "", err
	}
	req.Header.Set("Content-Type", form.FormDataContentType())
	req.Header.Set("Authorization", "Bearer "+t.apiKey)
	resp, err := t.client.Do(req)
	if err != nil {
		return "", fmt.Errorf("transcription: %w", err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 4<<20))
	if err != nil {
		return "", fmt.Errorf("transcription: %w", err)
	}
	if resp.StatusCode >= 400 {
		return "", fmt.Errorf("transcription %d: %s", resp.StatusCode, raw)
	}
	var out struct {
		Text string `json:"text"`
	}
	if err := json.Unmarshal(raw, &out); err != nil {
		return "", fmt.Errorf("transcription response: %w", err)
	}
	text := strings.TrimSpace(out.Text)
	if text == "" {
		return "", ErrNoSpeech
	}
	return text, nil
}
