package handler

import (
	"errors"
	"net/http"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/knowledge"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/service"
	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
)

// KnowledgeHandler exposes the knowledge base to administrators: which
// documents are indexed, and a button to re-read the documents folder.
type KnowledgeHandler struct {
	db       *gorm.DB
	indexer  *knowledge.Indexer
	searcher *knowledge.Searcher
	embedder *knowledge.Embedder
	uploads  *service.KnowledgeUploads
}

func NewKnowledgeHandler(db *gorm.DB, indexer *knowledge.Indexer, searcher *knowledge.Searcher, embedder *knowledge.Embedder, uploads *service.KnowledgeUploads) *KnowledgeHandler {
	return &KnowledgeHandler{db: db, indexer: indexer, searcher: searcher, embedder: embedder, uploads: uploads}
}

type knowledgeOverview struct {
	Documents         []model.KnowledgeDocument `json:"documents"`
	TotalChunks       int64                     `json:"total_chunks"`
	EmbeddingsEnabled bool                      `json:"embeddings_enabled"`
	EmbeddingModel    string                    `json:"embedding_model,omitempty"`
	ReadOnly          bool                      `json:"read_only"`
	Sync              *knowledge.Report         `json:"sync,omitempty"`
}

// List returns every indexed document with the state of the last sync.
func (h *KnowledgeHandler) List(c *gin.Context) {
	var docs []model.KnowledgeDocument
	if err := h.db.Order("category ASC, title ASC").Find(&docs).Error; err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": publicError(c, err)})
		return
	}
	var chunks int64
	h.db.Model(&model.KnowledgeChunk{}).Count(&chunks)
	overview := knowledgeOverview{
		Documents:         docs,
		TotalChunks:       chunks,
		EmbeddingsEnabled: h.embedder.Enabled(),
		ReadOnly:          h.indexer.ReadOnly(),
		Sync:              h.indexer.LastReport(),
	}
	if h.embedder.Enabled() {
		overview.EmbeddingModel = h.embedder.Model()
	}
	c.JSON(http.StatusOK, overview)
}

// Sync starts re-reading the documents folder in the background.
// ?force=true re-indexes unchanged files too.
func (h *KnowledgeHandler) Sync(c *gin.Context) {
	if err := h.indexer.StartAsync(c.Query("force") == "true"); err != nil {
		if errors.Is(err, knowledge.ErrReadOnly) {
			c.JSON(http.StatusConflict, gin.H{
				"error": "Indexarea este dezactivată pe acest server. Baza de cunoștințe se pregătește local și se publică separat.",
				"code":  "knowledge_read_only",
			})
			return
		}
		if errors.Is(err, knowledge.ErrSyncRunning) {
			c.JSON(http.StatusConflict, gin.H{"error": "sync_already_running"})
			return
		}
		c.JSON(http.StatusInternalServerError, gin.H{"error": publicError(c, err)})
		return
	}
	c.JSON(http.StatusAccepted, gin.H{"sync": h.indexer.LastReport()})
}

// Upload adds a document or a recording to the knowledge base.
func (h *KnowledgeHandler) Upload(c *gin.Context) {
	files := extractFiles(c)
	if len(files) != 1 {
		c.JSON(http.StatusBadRequest, gin.H{"error": "file is required"})
		return
	}
	doc, err := h.uploads.AddFile(c.Request.Context(), files[0], c.PostForm("title"), c.PostForm("category"), chatUserID(c))
	h.saved(c, doc, err)
}

// SaveAnswer keeps an answer the team approved, for similar questions.
func (h *KnowledgeHandler) SaveAnswer(c *gin.Context) {
	var body struct {
		Question string `json:"question"`
		Answer   string `json:"answer"`
	}
	if err := c.ShouldBindJSON(&body); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "invalid body"})
		return
	}
	doc, err := h.uploads.AddAnswer(c.Request.Context(), body.Question, body.Answer, chatUserID(c))
	h.saved(c, doc, err)
}

func (h *KnowledgeHandler) saved(c *gin.Context, doc *model.KnowledgeDocument, err error) {
	if err != nil {
		status := statusFromErr(err)
		if errors.Is(err, knowledge.ErrNoText) {
			status = http.StatusBadRequest
		}
		c.JSON(status, gin.H{"error": publicError(c, err)})
		return
	}
	c.JSON(http.StatusCreated, doc)
}

// DeleteUpload removes a material that was added in the app.
func (h *KnowledgeHandler) DeleteUpload(c *gin.Context) {
	if err := h.indexer.DeleteUpload(c.Param("id")); err != nil {
		c.JSON(statusFromErr(err), gin.H{"error": publicError(c, err)})
		return
	}
	c.Status(http.StatusNoContent)
}

// Search runs a retrieval query, so the admin can check what the assistant
// would find for a question.
func (h *KnowledgeHandler) Search(c *gin.Context) {
	query := c.Query("q")
	if query == "" {
		c.JSON(http.StatusBadRequest, gin.H{"error": "q is required"})
		return
	}
	results, err := h.searcher.Search(c.Request.Context(), query)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": publicError(c, err)})
		return
	}
	c.JSON(http.StatusOK, results)
}
