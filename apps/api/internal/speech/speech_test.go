package speech

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestTranscribeSendsRecordingAndReturnsText(t *testing.T) {
	answer := `{"text":" Bună, am o întrebare. "}`
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if err := r.ParseMultipartForm(1 << 20); err != nil {
			t.Error(err)
		}
		file := r.MultipartForm.File["file"]
		if len(file) != 1 || file[0].Filename != "audio.ogg" {
			t.Errorf("file: %+v", file)
		}
		if r.FormValue("model") != "gpt-transcribe" || r.FormValue("languages[]") != "ro" || r.FormValue("language") != "" {
			t.Errorf("form: %v", r.MultipartForm.Value)
		}
		_, _ = w.Write([]byte(answer))
	}))
	defer server.Close()
	tr := &Transcriber{baseURL: server.URL, apiKey: "k", model: "gpt-transcribe", client: server.Client()}
	text, err := tr.Transcribe(context.Background(), "PTT-1.opus", []byte("OggS"))
	if err != nil || text != "Bună, am o întrebare." {
		t.Fatalf("got %q %v", text, err)
	}
	answer = `{"text":""}`
	if _, err := tr.Transcribe(context.Background(), "a.ogg", nil); !errors.Is(err, ErrNoSpeech) {
		t.Fatalf("empty transcript: %v", err)
	}
	if _, err := (&Transcriber{}).Transcribe(context.Background(), "a.ogg", nil); !errors.Is(err, ErrDisabled) {
		t.Fatalf("no key: %v", err)
	}
}

func TestValidContent(t *testing.T) {
	if !ValidContent(".webm", []byte{0x1a, 0x45, 0xdf, 0xa3, 0}) || !ValidContent(".m4a", []byte("\x00\x00\x00\x1cftypiso5....")) {
		t.Fatal("browser recording rejected")
	}
	if ValidContent(".mp3", []byte("<html>")) || ValidContent(".ogg", []byte("RIFF")) || ValidContent(".mp4", []byte("....ftyp")) {
		t.Fatal("wrong content accepted")
	}
}
