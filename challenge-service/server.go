package main

import (
	"crypto/ecdsa"
	"crypto/ed25519"
	"crypto/sha256"
	"crypto/x509"
	"embed"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io/fs"
	"log"
	"math/rand"
	"net/http"
	"strings"
	"sync"
	"time"
)

//go:embed all:web
var webFS embed.FS

type Config struct {
	ListenAddr      string
	AllowedOrigins  []string
	AllowEmptyOrig  bool
	TTL             time.Duration
	SessionMaxAge   time.Duration
	Mode            string // "digits" or "phrase"
	Digits          int
	PhrasePool      []string
	ServiceToken    string
	MaxClockSkew    time.Duration
	MinFrameSamples int
	VerifierBase    string // handed to the browser at /config.js
}

type Server struct {
	cfg      Config
	store    *Store
	priv     ed25519.PrivateKey
	pub      ed25519.PublicKey
	phraseMu sync.Mutex
	rnd      *rand.Rand
}

func NewServer(cfg Config, store *Store, priv ed25519.PrivateKey) *Server {
	return &Server{
		cfg:   cfg,
		store: store,
		priv:  priv,
		pub:   priv.Public().(ed25519.PublicKey),
		rnd:   rand.New(rand.NewSource(time.Now().UnixNano())),
	}
}

func (s *Server) originAllowed(origin string) bool {
	if origin == "" {
		return s.cfg.AllowEmptyOrig
	}
	for _, o := range s.cfg.AllowedOrigins {
		if strings.EqualFold(strings.TrimRight(o, "/"), strings.TrimRight(origin, "/")) {
			return true
		}
	}
	return false
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}

func writeErr(w http.ResponseWriter, code int, reason, detail string) {
	writeJSON(w, code, map[string]any{"ok": false, "reason": reason, "detail": detail})
}

func (s *Server) cors(w http.ResponseWriter, r *http.Request) bool {
	origin := r.Header.Get("Origin")
	if origin != "" && s.originAllowed(origin) {
		w.Header().Set("Access-Control-Allow-Origin", origin)
		w.Header().Set("Vary", "Origin")
		w.Header().Set("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
		w.Header().Set("Access-Control-Allow-Headers", "Content-Type, X-Service-Token")
		w.Header().Set("Access-Control-Max-Age", "600")
	}
	if r.Method == http.MethodOptions {
		w.WriteHeader(http.StatusNoContent)
		return true
	}
	return false
}

func (s *Server) requireService(w http.ResponseWriter, r *http.Request) bool {
	if s.cfg.ServiceToken == "" {
		return true
	}
	if r.Header.Get("X-Service-Token") != s.cfg.ServiceToken {
		writeErr(w, http.StatusUnauthorized, "service_auth_failed", "missing or wrong service token")
		return false
	}
	return true
}

type sessionReq struct {
	CredentialPubkey string `json:"credential_pubkey"`
	ClientTimeMS     int64  `json:"client_time_ms"`
}

type sessionResp struct {
	OK           bool   `json:"ok"`
	SessionID    string `json:"session_id"`
	ServerTimeMS int64  `json:"server_time_ms"`
	TTLSeconds   int    `json:"ttl_seconds"`
}

func (s *Server) handleSession(w http.ResponseWriter, r *http.Request) {
	origin := r.Header.Get("Origin")
	if !s.originAllowed(origin) {
		writeErr(w, http.StatusForbidden, "origin_not_allowed", origin)
		return
	}
	var req sessionReq
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeErr(w, http.StatusBadRequest, "bad_request", err.Error())
		return
	}
	der, err := base64.StdEncoding.DecodeString(req.CredentialPubkey)
	if err != nil {
		writeErr(w, http.StatusBadRequest, "bad_credential", "public key is not base64")
		return
	}
	pub, err := x509.ParsePKIXPublicKey(der)
	if err != nil {
		writeErr(w, http.StatusBadRequest, "bad_credential", "public key is not SPKI DER")
		return
	}
	if _, ok := pub.(*ecdsa.PublicKey); !ok {
		writeErr(w, http.StatusBadRequest, "bad_credential", "credential must be ECDSA P-256")
		return
	}
	sid, err := randomToken(16)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "rng_failed", err.Error())
		return
	}
	credID := sha256Hex(base64.StdEncoding.EncodeToString(der))
	if err := s.store.CreateSession(sid, credID, base64.StdEncoding.EncodeToString(der), nowMS()); err != nil {
		writeErr(w, http.StatusInternalServerError, "store_failed", err.Error())
		return
	}
	writeJSON(w, http.StatusOK, sessionResp{OK: true, SessionID: sid, ServerTimeMS: nowMS(), TTLSeconds: int(s.cfg.TTL.Seconds())})
}

type challengeReq struct {
	SessionID string `json:"session_id"`
}

type challengeResp struct {
	OK           bool   `json:"ok"`
	ChallengeID  string `json:"challenge_id"`
	Token        string `json:"token"`
	Mode         string `json:"mode"`
	Content      string `json:"content"`
	ExpiresAtMS  int64  `json:"expires_at_ms"`
	ServerTimeMS int64  `json:"server_time_ms"`
	Nonce        string `json:"nonce"`
}

func (s *Server) handleChallenge(w http.ResponseWriter, r *http.Request) {
	origin := r.Header.Get("Origin")
	if !s.originAllowed(origin) {
		writeErr(w, http.StatusForbidden, "origin_not_allowed", origin)
		return
	}
	var req challengeReq
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeErr(w, http.StatusBadRequest, "bad_request", err.Error())
		return
	}
	sess, err := s.store.GetSession(req.SessionID)
	if err != nil {
		writeErr(w, http.StatusNotFound, "session_not_found", req.SessionID)
		return
	}
	if nowMS()-sess.CreatedMS > s.cfg.SessionMaxAge.Milliseconds() {
		writeErr(w, http.StatusGone, "session_expired", "session older than the maximum age")
		return
	}
	var content string
	switch s.cfg.Mode {
	case "phrase":
		s.phraseMu.Lock()
		if len(s.cfg.PhrasePool) == 0 {
			s.phraseMu.Unlock()
			writeErr(w, http.StatusInternalServerError, "phrase_pool_empty", "no phrases configured")
			return
		}
		content = s.cfg.PhrasePool[s.rnd.Intn(len(s.cfg.PhrasePool))]
		s.phraseMu.Unlock()
	default:
		d, err := sixDigits()
		if err != nil {
			writeErr(w, http.StatusInternalServerError, "rng_failed", err.Error())
			return
		}
		content = d
	}
	cid, err := randomToken(16)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "rng_failed", err.Error())
		return
	}
	nonce, err := randomToken(16)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "rng_failed", err.Error())
		return
	}
	iat := nowMS()
	p := TokenPayload{
		V:            1,
		ChallengeID:  cid,
		SessionID:    req.SessionID,
		Nonce:        nonce,
		Mode:         s.cfg.Mode,
		Content:      content,
		ContentHash:  sha256Hex(content),
		Origin:       origin,
		CredentialID: sess.CredentialID,
		IssuedAtMS:   iat,
		ExpiresAtMS:  iat + s.cfg.TTL.Milliseconds(),
		JTI:          cid,
	}
	if err := s.store.InsertChallenge(p); err != nil {
		writeErr(w, http.StatusInternalServerError, "store_failed", err.Error())
		return
	}
	tok, err := signToken(s.priv, p)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "sign_failed", err.Error())
		return
	}
	writeJSON(w, http.StatusOK, challengeResp{
		OK: true, ChallengeID: cid, Token: tok, Mode: p.Mode, Content: content,
		ExpiresAtMS: p.ExpiresAtMS, ServerTimeMS: nowMS(), Nonce: nonce,
	})
}

type presentationReq struct {
	Token        string  `json:"token"`
	Origin       string  `json:"origin"`
	ProofSigB64  string  `json:"proof_signature"`
	TimestampsMS []int64 `json:"timestamps_ms"`
}

type presentationResp struct {
	OK          bool     `json:"ok"`
	ChallengeID string   `json:"challenge_id"`
	SessionID   string   `json:"session_id"`
	Mode        string   `json:"mode"`
	Content     string   `json:"content"`
	ContentHash string   `json:"content_hash"`
	Reasons     []string `json:"reasons"`
}

func (s *Server) handlePresentation(w http.ResponseWriter, r *http.Request) {
	if !s.requireService(w, r) {
		return
	}
	var req presentationReq
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeErr(w, http.StatusBadRequest, "bad_request", err.Error())
		return
	}
	p, err := verifyToken(s.pub, req.Token)
	if err != nil {
		writeErr(w, http.StatusBadRequest, "token_signature_invalid", "challenge token does not verify")
		return
	}
	now := nowMS()
	if now > p.ExpiresAtMS {
		writeErr(w, http.StatusGone, "challenge_expired", "challenge TTL elapsed")
		return
	}
	if !strings.EqualFold(strings.TrimRight(req.Origin, "/"), strings.TrimRight(p.Origin, "/")) {
		writeErr(w, http.StatusForbidden, "origin_mismatch", req.Origin+" != "+p.Origin)
		return
	}
	sess, err := s.store.GetSession(p.SessionID)
	if err != nil {
		writeErr(w, http.StatusNotFound, "session_not_found", p.SessionID)
		return
	}
	if sess.CredentialID != p.CredentialID {
		writeErr(w, http.StatusForbidden, "credential_mismatch", "session credential does not match token")
		return
	}
	der, err := base64.StdEncoding.DecodeString(sess.PubkeyB64)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "store_failed", err.Error())
		return
	}
	if err := verifyProof(der, proofMessage(p.ChallengeID, p.SessionID, p.Nonce), req.ProofSigB64); err != nil {
		writeErr(w, http.StatusUnauthorized, "proof_invalid", err.Error())
		return
	}
	if reason := s.checkTimestampChain(p, req.TimestampsMS); reason != "" {
		writeErr(w, http.StatusBadRequest, "timestamp_chain_invalid", reason)
		return
	}
	if _, err := s.store.ConsumeChallenge(p.ChallengeID, now); err != nil {
		switch {
		case errors.Is(err, errConsumed):
			writeErr(w, http.StatusConflict, "challenge_already_consumed", "this challenge was already presented")
		case errors.Is(err, errExpired):
			writeErr(w, http.StatusGone, "challenge_expired", "challenge TTL elapsed")
		case errors.Is(err, errNotFound):
			writeErr(w, http.StatusNotFound, "challenge_unknown", p.ChallengeID)
		default:
			writeErr(w, http.StatusInternalServerError, "store_failed", err.Error())
		}
		return
	}
	writeJSON(w, http.StatusOK, presentationResp{
		OK: true, ChallengeID: p.ChallengeID, SessionID: p.SessionID,
		Mode: p.Mode, Content: p.Content, ContentHash: p.ContentHash, Reasons: []string{},
	})
}

// checkTimestampChain rejects a presentation whose frame clock is not a
// monotonic chain inside the challenge window.
func (s *Server) checkTimestampChain(p TokenPayload, ts []int64) string {
	if len(ts) < s.cfg.MinFrameSamples {
		return "too_few_frame_timestamps"
	}
	skew := s.cfg.MaxClockSkew.Milliseconds()
	for i := 1; i < len(ts); i++ {
		if ts[i] < ts[i-1] {
			return "timestamps_not_monotonic"
		}
	}
	if ts[0] < p.IssuedAtMS-skew {
		return "first_frame_before_challenge"
	}
	if ts[len(ts)-1] > p.ExpiresAtMS+skew {
		return "last_frame_after_expiry"
	}
	return ""
}

func verifyProof(der []byte, msg []byte, sigB64 string) error {
	pk, err := x509.ParsePKIXPublicKey(der)
	if err != nil {
		return errors.New("credential_unparseable")
	}
	pub, ok := pk.(*ecdsa.PublicKey)
	if !ok {
		return errors.New("credential_not_ecdsa")
	}
	sig, err := base64.StdEncoding.DecodeString(sigB64)
	if err != nil {
		return errors.New("proof_not_base64")
	}
	sum := sha256.Sum256(msg)
	if !ecdsa.VerifyASN1(pub, sum[:], sig) {
		return errors.New("proof_signature_invalid")
	}
	return nil
}

type auditReq struct {
	ChallengeID string          `json:"challenge_id"`
	SessionID   string          `json:"session_id"`
	Decision    string          `json:"decision"`
	ReasonCodes []string        `json:"reason_codes"`
	FusedScore  float64         `json:"fused_score"`
	Checks      json.RawMessage `json:"checks"`
	MediaSHA256 string          `json:"media_sha256"`
}

func (s *Server) handleAudit(w http.ResponseWriter, r *http.Request) {
	if !s.requireService(w, r) {
		return
	}
	var req auditReq
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeErr(w, http.StatusBadRequest, "bad_request", err.Error())
		return
	}
	rc, _ := json.Marshal(req.ReasonCodes)
	if err := s.store.InsertAudit(AuditRow{
		ChallengeID: req.ChallengeID, SessionID: req.SessionID, Decision: req.Decision,
		ReasonCodes: string(rc), FusedScore: req.FusedScore, ChecksJSON: string(req.Checks), MediaSHA256: req.MediaSHA256,
	}); err != nil {
		writeErr(w, http.StatusInternalServerError, "store_failed", err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/v1/session", s.guard(s.handleSession))
	mux.HandleFunc("/v1/challenge", s.guard(s.handleChallenge))
	mux.HandleFunc("/v1/presentation", s.guard(s.handlePresentation))
	mux.HandleFunc("/v1/audit", s.guard(s.handleAudit))
	mux.HandleFunc("/v1/keys", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]string{
			"alg": "ed25519",
			"key": base64.StdEncoding.EncodeToString(s.pub),
		})
	})
	mux.HandleFunc("/v1/health", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "mode": s.cfg.Mode, "ttl_s": int(s.cfg.TTL.Seconds())})
	})
	// The client asks for this before it does anything. Serving it from the same
	// origin is what makes a single-service deploy work with no build step: the
	// browser learns where the verifier is at load time instead of at build time.
	mux.HandleFunc("/config.js", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/javascript")
		w.Header().Set("Cache-Control", "no-store")
		cfg := map[string]string{"challengeBase": "", "verifierBase": s.cfg.VerifierBase}
		body, _ := json.Marshal(cfg)
		_, _ = w.Write([]byte("window.__INJECTGUARD__ = " + string(body) + ";\n"))
	})
	sub, err := fs.Sub(webFS, "web")
	if err != nil {
		log.Fatalf("web assets: %v", err)
	}
	mux.Handle("/", http.FileServer(http.FS(sub)))
	return mux
}

func (s *Server) guard(h http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if s.cors(w, r) {
			return
		}
		if r.Method != http.MethodPost {
			writeErr(w, http.StatusMethodNotAllowed, "method_not_allowed", r.Method)
			return
		}
		h(w, r)
	}
}
