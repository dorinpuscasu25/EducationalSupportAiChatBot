package knowledge

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/google/uuid"
	"gorm.io/datatypes"
	"gorm.io/gorm"
)

// UploadPrefix marks materials added in the app. They live only in the
// database: folder synchronisation and release imports leave them alone, and
// release exports do not contain them.
const UploadPrefix = "incarcate/"

// ErrNotUpload means the document came from the folder or a release and
// cannot be deleted from the app.
var ErrNotUpload = errors.New("invalid document: not_uploaded")

// Upload is one material added in the app.
type Upload struct {
	Title    string
	Category string
	FileType string // "pdf", "mp3", "text"…
	Size     int64
	Blocks   []Block
	ActorID  string
}

// AddUpload indexes a material added in the app. It works on read-only
// deployments too: those only protect the published base from the folder.
func (ix *Indexer) AddUpload(ctx context.Context, up Upload) (*model.KnowledgeDocument, error) {
	chunks := BuildChunks(up.Blocks)
	if len(chunks) == 0 {
		return nil, ErrNoText
	}
	hash := sha256.New()
	for _, c := range chunks {
		hash.Write([]byte(c.Content))
	}
	sum := hex.EncodeToString(hash.Sum(nil))
	var same int64
	if err := ix.db.Model(&model.KnowledgeDocument{}).Where("sha256 = ? AND path LIKE ?", sum, UploadPrefix+"%").Count(&same).Error; err != nil {
		return nil, err
	}
	if same > 0 {
		return nil, ErrDuplicateUpload
	}
	now := time.Now()
	meta, _ := json.Marshal(map[string]any{"uploaded_by": up.ActorID})
	doc := model.KnowledgeDocument{
		Path: UploadPrefix + uuid.NewString(), Title: truncate(strings.TrimSpace(up.Title), 480), Category: truncate(strings.TrimSpace(up.Category), 250),
		FileType: up.FileType, SizeBytes: up.Size, SHA256: sum, Status: model.DocumentStatusReady, IndexedAt: &now, Metadata: datatypes.JSON(meta),
	}
	if err := ix.store(ctx, &doc, chunks); err != nil {
		return nil, err
	}
	// No folder sync will retry these vectors, so ask for the upload again.
	if ix.embedder.Enabled() && !doc.Embedded {
		if err := ix.deleteDocument(doc.ID); err != nil {
			return nil, err
		}
		return nil, errors.New("upload could not be embedded")
	}
	return &doc, nil
}

// ErrDuplicateUpload means the same text was already added.
var ErrDuplicateUpload = errors.New("document already uploaded")

// DeleteUpload removes a material added in the app.
func (ix *Indexer) DeleteUpload(id string) error {
	var doc model.KnowledgeDocument
	if err := ix.db.First(&doc, "id = ?", id).Error; err != nil {
		return err
	}
	if !strings.HasPrefix(doc.Path, UploadPrefix) {
		return ErrNotUpload
	}
	return ix.deleteDocument(id)
}

// store saves a document with its passages and, when possible, their vectors.
func (ix *Indexer) store(ctx context.Context, doc *model.KnowledgeDocument, chunks []Chunk) error {
	var vectors [][]float32
	if len(chunks) > 0 && ix.embedder.Enabled() {
		inputs := make([]string, len(chunks))
		for i, c := range chunks {
			inputs[i] = embeddingInput(doc.Title, c)
		}
		var err error
		if vectors, err = ix.embedder.Embed(ctx, inputs); err != nil {
			// Keep the document searchable by text; the next sync retries vectors.
			logEmbeddingFailure(doc.Path, err)
			vectors = nil
		}
	}
	return ix.db.Transaction(func(tx *gorm.DB) error {
		if err := tx.Save(doc).Error; err != nil {
			return err
		}
		if err := tx.Where("document_id = ?", doc.ID).Delete(&model.KnowledgeChunk{}).Error; err != nil {
			return err
		}
		for i, c := range chunks {
			row := model.KnowledgeChunk{
				DocumentID: doc.ID,
				Ordinal:    c.Ordinal,
				Heading:    headingFor(doc.Title, c.Heading),
				Content:    c.Content,
				PageStart:  c.PageStart,
				PageEnd:    c.PageEnd,
			}
			if err := tx.Create(&row).Error; err != nil {
				return err
			}
			if vectors != nil {
				if err := tx.Exec(`UPDATE knowledge_chunks SET embedding = ?::vector WHERE id = ?`,
					vectorLiteral(vectors[i]), row.ID).Error; err != nil {
					return err
				}
			}
		}
		return tx.Model(doc).Updates(map[string]any{
			"chunk_count": len(chunks),
			"embedded":    vectors != nil,
		}).Error
	})
}
