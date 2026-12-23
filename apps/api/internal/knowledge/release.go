package knowledge

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"path"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/google/uuid"
	"gorm.io/datatypes"
	"gorm.io/gorm"
)

const ReleaseSchemaVersion = 1

// Release is a portable knowledge-only snapshot. It never contains application
// accounts, conversations, settings or API credentials.
type Release struct {
	SchemaVersion  int               `json:"schema_version"`
	EmbeddingModel string            `json:"embedding_model"`
	Dimension      int               `json:"dimension"`
	CreatedAt      string            `json:"created_at,omitempty"`
	Documents      []ReleaseDocument `json:"documents"`
}

type ReleaseDocument struct {
	ID       string         `json:"id,omitempty"`
	SourceID string         `json:"source_id"`
	Path     string         `json:"path"`
	Title    string         `json:"title"`
	Category string         `json:"category,omitempty"`
	FileType string         `json:"file_type,omitempty"`
	SHA256   string         `json:"sha256"`
	Metadata map[string]any `json:"metadata,omitempty"`
	Chunks   []ReleaseChunk `json:"chunks"`
}

type ReleaseChunk struct {
	ID        string    `json:"id,omitempty"`
	Ordinal   int       `json:"ordinal"`
	Heading   string    `json:"heading,omitempty"`
	Content   string    `json:"content"`
	PageStart int       `json:"page_start,omitempty"`
	PageEnd   int       `json:"page_end,omitempty"`
	Embedding []float32 `json:"embedding,omitempty"`
}

type ReleaseOptions struct {
	Model           string
	Dimension       int
	AllowUnembedded bool
}

type ReleaseReport struct {
	Documents  int `json:"documents"`
	Chunks     int `json:"chunks"`
	Vectors    int `json:"vectors"`
	Unembedded int `json:"unembedded"`
}

// ReadRelease rejects misspelled fields and trailing data before database setup.
func ReadRelease(reader io.Reader, options ReleaseOptions) (*Release, error) {
	decoder := json.NewDecoder(io.LimitReader(reader, 512<<20))
	decoder.DisallowUnknownFields()
	var release Release
	if err := decoder.Decode(&release); err != nil {
		return nil, fmt.Errorf("read knowledge release: %w", err)
	}
	var extra any
	if err := decoder.Decode(&extra); !errors.Is(err, io.EOF) {
		return nil, errors.New("knowledge release must contain exactly one JSON object")
	}
	if err := ValidateRelease(&release, options); err != nil {
		return nil, err
	}
	return &release, nil
}

// ValidateRelease checks the entire snapshot, including all vectors, before any
// existing knowledge rows can be replaced. A SHA256 records source provenance;
// the original files are intentionally not required on the serving server.
func ValidateRelease(release *Release, options ReleaseOptions) error {
	if release == nil || release.SchemaVersion != ReleaseSchemaVersion {
		return errors.New("unsupported knowledge release schema_version")
	}
	if strings.TrimSpace(release.EmbeddingModel) == "" || release.Dimension <= 0 || release.Dimension > 16000 {
		return errors.New("knowledge release must specify its embedding model and dimension")
	}
	if options.Model != "" && release.EmbeddingModel != options.Model {
		return fmt.Errorf("embedding model mismatch: release %q, configured %q", release.EmbeddingModel, options.Model)
	}
	if options.Dimension > 0 && release.Dimension != options.Dimension {
		return fmt.Errorf("embedding dimension mismatch: release %d, configured %d", release.Dimension, options.Dimension)
	}
	if release.CreatedAt != "" {
		if _, err := time.Parse(time.RFC3339, release.CreatedAt); err != nil {
			return fmt.Errorf("invalid release created_at: %w", err)
		}
	}
	if len(release.Documents) == 0 {
		return errors.New("refusing an empty knowledge release")
	}
	paths, sources, ids := map[string]bool{}, map[string]bool{}, map[string]bool{}
	for i, document := range release.Documents {
		where := fmt.Sprintf("document %d", i)
		if !safeReleasePath(document.Path) || utf8.RuneCountInString(document.Path) > 1000 {
			return fmt.Errorf("%s has an invalid relative path", where)
		}
		if paths[document.Path] {
			return fmt.Errorf("duplicate document path %q", document.Path)
		}
		paths[document.Path] = true
		if strings.TrimSpace(document.SourceID) == "" || sources[document.SourceID] {
			return fmt.Errorf("%s has an empty or duplicate source_id", where)
		}
		sources[document.SourceID] = true
		if strings.TrimSpace(document.Title) == "" || utf8.RuneCountInString(document.Title) > 500 || utf8.RuneCountInString(document.Category) > 255 || len(document.FileType) > 20 {
			return fmt.Errorf("%s has invalid title, category or file_type", where)
		}
		if len(document.SHA256) != 64 || strings.Trim(document.SHA256, "0123456789abcdef") != "" {
			return fmt.Errorf("%s must have a lowercase SHA256", where)
		}
		docID := releaseDocumentID(document)
		if _, err := uuid.Parse(docID); err != nil || ids[docID] {
			return fmt.Errorf("%s has an invalid or duplicate id", where)
		}
		ids[docID] = true
		if _, err := json.Marshal(document.Metadata); err != nil {
			return fmt.Errorf("%s has invalid metadata: %w", where, err)
		}
		if len(document.Chunks) == 0 {
			return fmt.Errorf("%s has no chunks", where)
		}
		for ordinal, chunk := range document.Chunks {
			if chunk.Ordinal != ordinal || strings.TrimSpace(chunk.Content) == "" || !utf8.ValidString(chunk.Content) || utf8.RuneCountInString(chunk.Heading) > 500 {
				return fmt.Errorf("%s chunk %d has invalid ordinal, heading or content", where, ordinal)
			}
			if chunk.PageStart < 0 || chunk.PageEnd < 0 || (chunk.PageEnd != 0 && chunk.PageEnd < chunk.PageStart) {
				return fmt.Errorf("%s chunk %d has invalid page range", where, ordinal)
			}
			chunkID := releaseChunkID(docID, chunk)
			if _, err := uuid.Parse(chunkID); err != nil || ids[chunkID] {
				return fmt.Errorf("%s chunk %d has an invalid or duplicate id", where, ordinal)
			}
			ids[chunkID] = true
			if len(chunk.Embedding) == 0 && options.AllowUnembedded {
				continue
			}
			if len(chunk.Embedding) != release.Dimension {
				return fmt.Errorf("%s chunk %d has %d embedding dimensions, want %d (use --allow-unembedded only for text-only snapshots)", where, ordinal, len(chunk.Embedding), release.Dimension)
			}
			norm := float64(0)
			for _, value := range chunk.Embedding {
				if math.IsNaN(float64(value)) || math.IsInf(float64(value), 0) {
					return fmt.Errorf("%s chunk %d has a non-finite vector", where, ordinal)
				}
				norm += float64(value) * float64(value)
			}
			if norm == 0 {
				return fmt.Errorf("%s chunk %d has an unusable zero vector", where, ordinal)
			}
		}
	}
	return nil
}

func safeReleasePath(value string) bool {
	if value == "" || strings.ContainsAny(value, "\\\x00") || path.IsAbs(value) || path.Clean(value) != value || value == "." {
		return false
	}
	for _, part := range strings.Split(value, "/") {
		if part == ".." || part == "." || part == "" {
			return false
		}
	}
	return true
}

func releaseDocumentID(document ReleaseDocument) string {
	if document.ID != "" {
		if parsed, err := uuid.Parse(document.ID); err == nil {
			return parsed.String()
		}
		return document.ID
	}
	return uuid.NewSHA1(uuid.NameSpaceURL, []byte("edplatform:knowledge:document:"+document.SourceID)).String()
}

func releaseChunkID(documentID string, chunk ReleaseChunk) string {
	if chunk.ID != "" {
		if parsed, err := uuid.Parse(chunk.ID); err == nil {
			return parsed.String()
		}
		return chunk.ID
	}
	return uuid.NewSHA1(uuid.NameSpaceURL, []byte(fmt.Sprintf("edplatform:knowledge:chunk:%s:%d:%s", documentID, chunk.Ordinal, chunk.Content))).String()
}

// CheckReleaseDatabaseDimension is deliberately safe to call before SetupDB:
// the normal application's schema setup can replace an incompatible vector
// column. Snapshot commands refuse that destructive side effect instead.
func CheckReleaseDatabaseDimension(ctx context.Context, db *gorm.DB, dimension int) error {
	var current int
	if err := db.WithContext(ctx).Raw(`SELECT COALESCE((SELECT atttypmod FROM pg_attribute
		WHERE attrelid = to_regclass('knowledge_chunks') AND attname = 'embedding' AND NOT attisdropped), 0)`).Scan(&current).Error; err != nil {
		return err
	}
	if current != 0 && current != dimension {
		return fmt.Errorf("database embedding dimension is %d, configured %d; snapshot commands will not drop existing vectors", current, dimension)
	}
	return nil
}

// ImportRelease replaces only knowledge rows atomically. Existing conversations
// retain their source snapshots. No other application table is modified here.
func ImportRelease(ctx context.Context, db *gorm.DB, release *Release, options ReleaseOptions) (ReleaseReport, error) {
	var report ReleaseReport
	if err := ValidateRelease(release, options); err != nil {
		return report, err
	}
	if err := CheckReleaseDatabaseDimension(ctx, db, release.Dimension); err != nil {
		return report, err
	}
	err := db.WithContext(ctx).Transaction(func(tx *gorm.DB) error {
		if err := tx.Exec(`LOCK TABLE knowledge_documents, knowledge_chunks IN EXCLUSIVE MODE`).Error; err != nil {
			return err
		}
		if err := tx.Exec(`DELETE FROM knowledge_chunks WHERE document_id NOT IN (SELECT id FROM knowledge_documents WHERE path LIKE ?)`, UploadPrefix+"%").Error; err != nil {
			return err
		}
		if err := tx.Exec(`DELETE FROM knowledge_documents WHERE path NOT LIKE ?`, UploadPrefix+"%").Error; err != nil {
			return err
		}
		now := time.Now().UTC()
		for _, document := range release.Documents {
			metadata := make(map[string]any, len(document.Metadata)+1)
			for key, value := range document.Metadata {
				metadata[key] = value
			}
			metadata["_release"] = map[string]any{
				"source_id": document.SourceID, "embedding_model": release.EmbeddingModel,
				"dimension": release.Dimension, "schema_version": release.SchemaVersion,
				"created_at": release.CreatedAt,
			}
			encoded, err := json.Marshal(metadata)
			if err != nil {
				return err
			}
			embedded := true
			for _, chunk := range document.Chunks {
				if len(chunk.Embedding) == 0 {
					embedded = false
				}
			}
			row := model.KnowledgeDocument{
				ID: releaseDocumentID(document), Path: document.Path, Title: document.Title,
				Category: document.Category, FileType: document.FileType, SHA256: document.SHA256,
				Status: model.DocumentStatusReady, ChunkCount: len(document.Chunks), Embedded: embedded,
				IndexedAt: &now, Metadata: datatypes.JSON(encoded),
			}
			if err := tx.Create(&row).Error; err != nil {
				return err
			}
			for _, chunk := range document.Chunks {
				var vector any
				if len(chunk.Embedding) > 0 {
					vector = vectorLiteral(chunk.Embedding)
					report.Vectors++
				} else {
					report.Unembedded++
				}
				if err := tx.Exec(`INSERT INTO knowledge_chunks
					(id, document_id, ordinal, heading, content, page_start, page_end, created_at, embedding)
					VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?::vector)`,
					releaseChunkID(row.ID, chunk), row.ID, chunk.Ordinal, chunk.Heading, chunk.Content,
					chunk.PageStart, chunk.PageEnd, now, vector).Error; err != nil {
					return err
				}
				report.Chunks++
			}
			report.Documents++
		}
		return nil
	})
	if err != nil {
		return ReleaseReport{}, err
	}
	return report, nil
}

// ExportRelease reads a consistent knowledge-only snapshot and includes stored
// vectors, avoiding regeneration when moving from the local builder to a server.
func ExportRelease(ctx context.Context, db *gorm.DB, embeddingModel string, dimension int) (*Release, error) {
	release := &Release{SchemaVersion: ReleaseSchemaVersion, EmbeddingModel: embeddingModel, Dimension: dimension, CreatedAt: time.Now().UTC().Format(time.RFC3339)}
	if err := CheckReleaseDatabaseDimension(ctx, db, dimension); err != nil {
		return nil, err
	}
	err := db.WithContext(ctx).Transaction(func(tx *gorm.DB) error {
		// Keep the document list and its chunks from the same database version.
		if err := tx.Exec(`SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY`).Error; err != nil {
			return err
		}
		var documents []model.KnowledgeDocument
		if err := tx.Where("path NOT LIKE ?", UploadPrefix+"%").Order("path ASC").Find(&documents).Error; err != nil {
			return err
		}
		for _, row := range documents {
			if row.Status != model.DocumentStatusReady {
				continue
			}
			metadata := map[string]any{}
			if len(row.Metadata) > 0 {
				if err := json.Unmarshal(row.Metadata, &metadata); err != nil {
					return fmt.Errorf("document %s metadata: %w", row.ID, err)
				}
			}
			sourceID := row.ID
			if provenance, ok := metadata["_release"].(map[string]any); ok {
				if storedModel, ok := provenance["embedding_model"].(string); ok && storedModel != embeddingModel {
					return fmt.Errorf("document %s was indexed with model %q, configured %q", row.ID, storedModel, embeddingModel)
				}
				if storedID, ok := provenance["source_id"].(string); ok && storedID != "" {
					sourceID = storedID
				}
			}
			document := ReleaseDocument{ID: row.ID, SourceID: sourceID, Path: row.Path, Title: row.Title, Category: row.Category, FileType: row.FileType, SHA256: row.SHA256, Metadata: metadata}
			var chunks []struct {
				model.KnowledgeChunk
				Vector string `gorm:"column:vector"`
			}
			if err := tx.Raw(`SELECT id, document_id, ordinal, heading, content, page_start, page_end, created_at,
				COALESCE(embedding::text, '') AS vector FROM knowledge_chunks WHERE document_id = ? ORDER BY ordinal ASC`, row.ID).Scan(&chunks).Error; err != nil {
				return err
			}
			for _, chunk := range chunks {
				item := ReleaseChunk{ID: chunk.ID, Ordinal: chunk.Ordinal, Heading: chunk.Heading, Content: chunk.Content, PageStart: chunk.PageStart, PageEnd: chunk.PageEnd}
				if chunk.Vector != "" {
					if err := json.Unmarshal([]byte(chunk.Vector), &item.Embedding); err != nil {
						return fmt.Errorf("chunk %s vector: %w", chunk.ID, err)
					}
				}
				document.Chunks = append(document.Chunks, item)
			}
			release.Documents = append(release.Documents, document)
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	if len(release.Documents) > 0 {
		if err := ValidateRelease(release, ReleaseOptions{Model: embeddingModel, Dimension: dimension, AllowUnembedded: true}); err != nil {
			return nil, err
		}
	}
	return release, nil
}
