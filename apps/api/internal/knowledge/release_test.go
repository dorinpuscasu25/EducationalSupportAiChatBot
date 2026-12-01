package knowledge

import (
	"encoding/json"
	"math"
	"strings"
	"testing"
)

func validRelease() *Release {
	return &Release{
		SchemaVersion: 1, EmbeddingModel: "test-embedding", Dimension: 3,
		Documents: []ReleaseDocument{{SourceID: "source-1", Path: "M1/Lecția 1.md", Title: "Lecția 1", SHA256: strings.Repeat("a", 64), Metadata: map[string]any{"module_id": 1},
			Chunks: []ReleaseChunk{{Ordinal: 0, Content: "Explicație verificată.", Embedding: []float32{0.1, 0.2, 0.3}}}}},
	}
}

func TestReleaseValidationRejectsUnsafeSnapshots(t *testing.T) {
	cases := map[string]func(*Release){
		"schema":       func(r *Release) { r.SchemaVersion = 2 },
		"empty":        func(r *Release) { r.Documents = nil },
		"model":        func(r *Release) { r.EmbeddingModel = "wrong-model" },
		"dimension":    func(r *Release) { r.Dimension = 2 },
		"hash":         func(r *Release) { r.Documents[0].SHA256 = "missing-source-hash" },
		"path":         func(r *Release) { r.Documents[0].Path = "../private.md" },
		"windows_path": func(r *Release) { r.Documents[0].Path = `M1\lesson.md` },
		"absolute":     func(r *Release) { r.Documents[0].Path = "/lesson.md" },
		"title":        func(r *Release) { r.Documents[0].Title = " " },
		"source_id":    func(r *Release) { r.Documents[0].SourceID = "" },
		"document_id":  func(r *Release) { r.Documents[0].ID = "not-a-uuid" },
		"no_chunks":    func(r *Release) { r.Documents[0].Chunks = nil },
		"ordinal":      func(r *Release) { r.Documents[0].Chunks[0].Ordinal = 1 },
		"no_content":   func(r *Release) { r.Documents[0].Chunks[0].Content = "\n" },
		"page":         func(r *Release) { r.Documents[0].Chunks[0].PageStart = 3; r.Documents[0].Chunks[0].PageEnd = 2 },
		"short_vector": func(r *Release) { r.Documents[0].Chunks[0].Embedding = []float32{1} },
		"zero_vector":  func(r *Release) { r.Documents[0].Chunks[0].Embedding = []float32{0, 0, 0} },
		"infinite":     func(r *Release) { r.Documents[0].Chunks[0].Embedding[0] = float32(math.Inf(1)) },
		"nan":          func(r *Release) { r.Documents[0].Chunks[0].Embedding[0] = float32(math.NaN()) },
		"duplicate_path": func(r *Release) {
			d := r.Documents[0]
			d.SourceID = "other"
			r.Documents = append(r.Documents, d)
		},
		"duplicate_source": func(r *Release) {
			d := r.Documents[0]
			d.Path = "M1/other.md"
			r.Documents = append(r.Documents, d)
		},
		"duplicate_id": func(r *Release) {
			r.Documents[0].ID = "46cd2b7b-643c-5c6f-87d5-54139b41fb48"
			r.Documents[0].Chunks[0].ID = r.Documents[0].ID
		},
	}
	options := ReleaseOptions{Model: "test-embedding", Dimension: 3}
	if err := ValidateRelease(validRelease(), options); err != nil {
		t.Fatal(err)
	}
	for name, change := range cases {
		t.Run(name, func(t *testing.T) {
			r := validRelease()
			change(r)
			if err := ValidateRelease(r, options); err == nil {
				t.Fatal("unsafe release unexpectedly accepted")
			}
		})
	}
}

func TestUnembeddedReleaseRequiresExplicitOptIn(t *testing.T) {
	r := validRelease()
	r.Documents[0].Chunks[0].Embedding = nil
	if err := ValidateRelease(r, ReleaseOptions{Model: "test-embedding", Dimension: 3}); err == nil {
		t.Fatal("unembedded snapshot accepted without opt-in")
	}
	if err := ValidateRelease(r, ReleaseOptions{Model: "test-embedding", Dimension: 3, AllowUnembedded: true}); err != nil {
		t.Fatal(err)
	}
	// The demo option must not excuse malformed vectors that are present.
	r.Documents[0].Chunks[0].Embedding = []float32{1}
	if err := ValidateRelease(r, ReleaseOptions{AllowUnembedded: true}); err == nil {
		t.Fatal("partial vector accepted as unembedded")
	}
}

func TestReleaseReadRoundTripAndStrictShape(t *testing.T) {
	encoded, err := json.Marshal(validRelease())
	if err != nil {
		t.Fatal(err)
	}
	options := ReleaseOptions{Model: "test-embedding", Dimension: 3}
	r, err := ReadRelease(strings.NewReader(string(encoded)), options)
	if err != nil {
		t.Fatal(err)
	}
	if r.Documents[0].Chunks[0].Content != "Explicație verificată." {
		t.Fatal("text changed")
	}
	if _, err := ReadRelease(strings.NewReader(string(encoded)+` {}`), options); err == nil {
		t.Fatal("trailing object accepted")
	}
	unknown := strings.Replace(string(encoded), `"schema_version":1`, `"schema_version":1,"unexpected":true`, 1)
	if _, err := ReadRelease(strings.NewReader(unknown), options); err == nil {
		t.Fatal("unknown field accepted")
	}
}

func TestReleaseIDsStableAcrossImportsAndSensitiveToChunkChanges(t *testing.T) {
	d := validRelease().Documents[0]
	id := releaseDocumentID(d)
	if id != releaseDocumentID(d) {
		t.Fatal("document id is unstable")
	}
	chunkID := releaseChunkID(id, d.Chunks[0])
	if chunkID != releaseChunkID(id, d.Chunks[0]) {
		t.Fatal("chunk id is unstable")
	}
	d.Chunks[0].Content += " Clarificare."
	if chunkID == releaseChunkID(id, d.Chunks[0]) {
		t.Fatal("changed content reused a chunk id")
	}
	if id != releaseDocumentID(d) {
		t.Fatal("content change unexpectedly changed source identity")
	}
}
