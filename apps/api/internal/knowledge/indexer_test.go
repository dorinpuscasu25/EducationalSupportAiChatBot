package knowledge

import (
	"context"
	"errors"
	"fmt"
	"testing"
)

func TestReadOnlyIndexerRejectsEveryEntryPoint(t *testing.T) {
	// A nil database/embedder makes any accidental indexing fail immediately.
	for _, force := range []bool{false, true} {
		for _, running := range []bool{false, true} {
			t.Run(fmt.Sprintf("force=%t/running=%t", force, running), func(t *testing.T) {
				t.Setenv("KNOWLEDGE_READ_ONLY", "true")
				last := &Report{Scanned: 7}
				ix := NewIndexer(nil, nil, t.TempDir())
				ix.running, ix.last = running, last

				if err := ix.StartAsync(force); !errors.Is(err, ErrReadOnly) {
					t.Fatalf("StartAsync returned %v, want ErrReadOnly", err)
				}
				if report, err := ix.Sync(context.Background(), force); report != nil || !errors.Is(err, ErrReadOnly) {
					t.Fatalf("Sync returned (%+v, %v), want (nil, ErrReadOnly)", report, err)
				}
				if ix.running != running || ix.last != last || last.Scanned != 7 {
					t.Fatalf("blocked indexing changed state: running=%t report=%+v", ix.running, ix.last)
				}
			})
		}
	}
}

func TestReadOnlySettingAndDefaultSyncBehavior(t *testing.T) {
	for _, value := range []string{"", "false", "true", " TRUE "} {
		t.Run(value, func(t *testing.T) {
			t.Setenv("KNOWLEDGE_READ_ONLY", value)
			ix := NewIndexer(nil, nil, "")
			ix.running = true
			wantReadOnly := value == "true" || value == " TRUE "
			if ix.ReadOnly() != wantReadOnly {
				t.Fatalf("ReadOnly for %q = %t, want %t", value, ix.ReadOnly(), wantReadOnly)
			}
			wantErr := ErrSyncRunning
			if wantReadOnly {
				wantErr = ErrReadOnly
			}
			if err := ix.StartAsync(false); !errors.Is(err, wantErr) {
				t.Fatalf("StartAsync returned %v, want %v", err, wantErr)
			}
			if _, err := ix.Sync(context.Background(), false); !errors.Is(err, wantErr) {
				t.Fatalf("Sync returned %v, want %v", err, wantErr)
			}
		})
	}
}
