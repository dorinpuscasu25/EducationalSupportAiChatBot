package service

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/url"
	"os"
	"strings"
	"time"

	webpush "github.com/SherClockHolmes/webpush-go"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/domain/model"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/pkg/logger"
	"go.uber.org/zap"
	"gorm.io/gorm"
	"gorm.io/gorm/clause"
)

// PushMessage is what the service worker (apps/web/public/sw.js) shows.
type PushMessage struct {
	Title string `json:"title"`
	Body  string `json:"body"`
	// URL is the in-app path opened when the notification is clicked.
	URL string `json:"url"`
	// Tag groups notifications: a newer one with the same tag replaces the old.
	Tag string `json:"tag,omitempty"`
}

// PushService sends web push notifications (VAPID) to the browsers and
// installed apps users subscribed. Without VAPID keys it is disabled and
// every send is a no-op.
type PushService struct {
	db         *gorm.DB
	publicKey  string
	privateKey string
	subject    string
	// send is webpush.SendNotificationWithContext; replaced in tests.
	send func(context.Context, []byte, *webpush.Subscription, *webpush.Options) (*http.Response, error)
}

func NewPushService(db *gorm.DB) *PushService {
	return &PushService{
		db:         db,
		publicKey:  strings.TrimSpace(os.Getenv("VAPID_PUBLIC_KEY")),
		privateKey: strings.TrimSpace(os.Getenv("VAPID_PRIVATE_KEY")),
		subject:    orDefault(strings.TrimSpace(os.Getenv("VAPID_SUBJECT")), "mailto:admin@example.com"),
		send:       webpush.SendNotificationWithContext,
	}
}

// GenerateVAPIDKeys creates a key pair for VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY.
func GenerateVAPIDKeys() (publicKey, privateKey string, err error) {
	privateKey, publicKey, err = webpush.GenerateVAPIDKeys()
	return publicKey, privateKey, err
}

func (s *PushService) Enabled() bool {
	return s != nil && s.publicKey != "" && s.privateKey != ""
}

// PublicKey is the applicationServerKey browsers subscribe with.
func (s *PushService) PublicKey() string {
	if !s.Enabled() {
		return ""
	}
	return s.publicKey
}

var errInvalidSubscription = errors.New("invalid subscription")

// Subscribe stores (or moves to this user) a browser's subscription.
func (s *PushService) Subscribe(userID, endpoint, p256dh, auth, userAgent string) error {
	endpoint = strings.TrimSpace(endpoint)
	parsed, err := url.Parse(endpoint)
	if err != nil || parsed.Scheme != "https" || parsed.Host == "" || len(endpoint) > 2000 ||
		p256dh == "" || auth == "" || len(p256dh) > 255 || len(auth) > 255 {
		return errInvalidSubscription
	}
	sub := model.PushSubscription{UserID: userID, Endpoint: endpoint, P256dh: p256dh, Auth: auth, UserAgent: truncateRunes(userAgent, 500)}
	// One endpoint is one device: whoever signs in on it last receives its pushes.
	return s.db.Clauses(clause.OnConflict{
		Columns:   []clause.Column{{Name: "endpoint"}},
		DoUpdates: clause.AssignmentColumns([]string{"user_id", "p256dh", "auth", "user_agent", "updated_at"}),
	}).Create(&sub).Error
}

// Unsubscribe forgets a device of this user.
func (s *PushService) Unsubscribe(userID, endpoint string) error {
	return s.db.Where("user_id = ? AND endpoint = ?", userID, strings.TrimSpace(endpoint)).
		Delete(&model.PushSubscription{}).Error
}

// HasSubscription reports whether the user has at least one device subscribed.
func (s *PushService) HasSubscription(userID string) bool {
	var count int64
	s.db.Model(&model.PushSubscription{}).Where("user_id = ?", userID).Count(&count)
	return count > 0
}

// NotifyUsers sends a message to every device of the given users, in the
// background: a slow push service never delays a chat reply.
func (s *PushService) NotifyUsers(userIDs []string, msg PushMessage) {
	if !s.Enabled() || len(userIDs) == 0 {
		return
	}
	var subs []model.PushSubscription
	if err := s.db.Where("user_id IN ?", userIDs).Find(&subs).Error; err != nil {
		logger.Warn("Push subscriptions lookup failed", zap.Error(err))
		return
	}
	if len(subs) == 0 {
		return
	}
	payload, _ := json.Marshal(msg)
	go s.deliver(subs, payload)
}

func (s *PushService) deliver(subs []model.PushSubscription, payload []byte) {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	for _, sub := range subs {
		resp, err := s.send(ctx, payload, &webpush.Subscription{
			Endpoint: sub.Endpoint,
			Keys:     webpush.Keys{P256dh: sub.P256dh, Auth: sub.Auth},
		}, &webpush.Options{
			Subscriber:      s.subject,
			VAPIDPublicKey:  s.publicKey,
			VAPIDPrivateKey: s.privateKey,
			TTL:             24 * 60 * 60,
			Urgency:         webpush.UrgencyHigh,
		})
		if err != nil {
			logger.Warn("Push send failed", zap.Error(err))
			continue
		}
		resp.Body.Close()
		// Gone or unknown: the user uninstalled the app or revoked permission.
		if resp.StatusCode == http.StatusGone || resp.StatusCode == http.StatusNotFound {
			s.db.Delete(&model.PushSubscription{}, "id = ?", sub.ID)
		} else if resp.StatusCode >= 400 {
			logger.Warn("Push rejected", zap.Int("status", resp.StatusCode))
		}
	}
}
