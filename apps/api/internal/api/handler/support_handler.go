package handler

import (
	"net/http"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/service"
	"github.com/gin-gonic/gin"
)

// SupportHandler is the academy team's inbox: conversations that need a
// person, joining them and writing to the student.
type SupportHandler struct {
	support *service.SupportService
}

func NewSupportHandler(support *service.SupportService) *SupportHandler {
	return &SupportHandler{support: support}
}

func (h *SupportHandler) Inbox(c *gin.Context) {
	filter := c.DefaultQuery("filter", service.InboxAll)
	items, err := h.support.Inbox(chatUserID(c), filter, c.Query("q"))
	if err != nil {
		c.JSON(statusFromErr(err), gin.H{"error": publicError(c, err)})
		return
	}
	c.JSON(http.StatusOK, items)
}

func (h *SupportHandler) Summary(c *gin.Context) {
	summary, err := h.support.Summary(chatUserID(c))
	if err != nil {
		c.JSON(statusFromErr(err), gin.H{"error": publicError(c, err)})
		return
	}
	c.JSON(http.StatusOK, summary)
}

func (h *SupportHandler) Conversation(c *gin.Context) {
	conv, err := h.support.Conversation(c.Param("chatId"), chatUserID(c))
	if err != nil {
		c.JSON(statusFromErr(err), gin.H{"error": publicError(c, err)})
		return
	}
	c.JSON(http.StatusOK, conv)
}

func (h *SupportHandler) Join(c *gin.Context) {
	h.act(c, func(agent *model.User) error { return h.support.Join(c.Param("chatId"), agent) })
}

func (h *SupportHandler) Leave(c *gin.Context) {
	h.act(c, func(agent *model.User) error { return h.support.Leave(c.Param("chatId"), agent) })
}

func (h *SupportHandler) Send(c *gin.Context) {
	var body struct {
		Content string `json:"content"`
	}
	if err := c.ShouldBindJSON(&body); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "content is required"})
		return
	}
	agent, ok := currentStaff(c)
	if !ok {
		return
	}
	msg, err := h.support.Send(c.Param("chatId"), agent, body.Content)
	if err != nil {
		c.JSON(statusFromErr(err), gin.H{"error": publicError(c, err)})
		return
	}
	c.JSON(http.StatusOK, msg)
}

// Approve sends a draft answer, as edited, to the student.
func (h *SupportHandler) Approve(c *gin.Context) {
	var body struct {
		Content string `json:"content"`
	}
	if err := c.ShouldBindJSON(&body); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "content is required"})
		return
	}
	h.act(c, func(agent *model.User) error {
		return h.support.Approve(c.Param("chatId"), c.Param("messageId"), agent, body.Content)
	})
}

// Dictate turns a recording into a message the team member can edit and send.
func (h *SupportHandler) Dictate(c *gin.Context) {
	files := extractFiles(c)
	if len(files) != 1 {
		c.JSON(http.StatusBadRequest, gin.H{"error": "file is required"})
		return
	}
	out, err := h.support.Dictate(c.Request.Context(), c.Param("chatId"), files[0])
	if err != nil {
		c.JSON(statusFromErr(err), gin.H{"error": publicError(c, err)})
		return
	}
	c.JSON(http.StatusOK, out)
}

func (h *SupportHandler) DownloadAttachment(c *gin.Context) {
	att, err := h.support.Attachment(c.Param("chatId"), c.Param("attachmentId"))
	if err != nil {
		c.Status(http.StatusNotFound)
		return
	}
	ServeAttachment(c, att)
}

// act runs a join/leave and answers with the conversation as it is now.
func (h *SupportHandler) act(c *gin.Context, do func(*model.User) error) {
	agent, ok := currentStaff(c)
	if !ok {
		return
	}
	if err := do(agent); err != nil {
		c.JSON(statusFromErr(err), gin.H{"error": publicError(c, err)})
		return
	}
	h.Conversation(c)
}

func currentStaff(c *gin.Context) (*model.User, bool) {
	if v, ok := c.Get("user"); ok {
		if user, ok := v.(*model.User); ok && user.IsStaff() {
			return user, true
		}
	}
	c.JSON(http.StatusForbidden, gin.H{"error": "staff access required"})
	return nil, false
}

// PushHandler manages a user's devices for web push notifications.
type PushHandler struct {
	push *service.PushService
}

func NewPushHandler(push *service.PushService) *PushHandler {
	return &PushHandler{push: push}
}

// Config tells the browser whether push works and which key to subscribe with.
func (h *PushHandler) Config(c *gin.Context) {
	c.JSON(http.StatusOK, gin.H{
		"enabled":    h.push.Enabled(),
		"public_key": h.push.PublicKey(),
		"subscribed": h.push.Enabled() && h.push.HasSubscription(chatUserID(c)),
	})
}

type pushSubscriptionBody struct {
	Endpoint string `json:"endpoint" binding:"required"`
	Keys     struct {
		P256dh string `json:"p256dh"`
		Auth   string `json:"auth"`
	} `json:"keys"`
}

func (h *PushHandler) Subscribe(c *gin.Context) {
	if !h.push.Enabled() {
		c.JSON(http.StatusServiceUnavailable, gin.H{"error": "push_disabled"})
		return
	}
	var body pushSubscriptionBody
	if err := c.ShouldBindJSON(&body); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "invalid subscription"})
		return
	}
	if err := h.push.Subscribe(chatUserID(c), body.Endpoint, body.Keys.P256dh, body.Keys.Auth, c.Request.UserAgent()); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "invalid subscription"})
		return
	}
	c.Status(http.StatusNoContent)
}

func (h *PushHandler) Unsubscribe(c *gin.Context) {
	var body struct {
		Endpoint string `json:"endpoint" binding:"required"`
	}
	if err := c.ShouldBindJSON(&body); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "endpoint is required"})
		return
	}
	if err := h.push.Unsubscribe(chatUserID(c), body.Endpoint); err != nil {
		c.JSON(statusFromErr(err), gin.H{"error": publicError(c, err)})
		return
	}
	c.Status(http.StatusNoContent)
}
