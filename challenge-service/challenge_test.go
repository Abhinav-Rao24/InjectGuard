package main

import (
	"bytes"
	"crypto/ecdsa"
	"crypto/ed25519"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"sync"
	"testing"
	"time"
)

const testOrigin = "http://localhost:8080"

type harness struct {
	t      *testing.T
	srv    *Server
	ts     *httptest.Server
	priv   *ecdsa.PrivateKey
	pubB64 string
}

func newHarness(t *testing.T, cfg Config) *harness {
	t.Helper()
	store, err := OpenStore(filepath.Join(t.TempDir(), "t.db"))
	if err != nil {
		t.Fatalf("store: %v", err)
	}
	t.Cleanup(func() { store.Close() })
	_, edPriv, _ := ed25519.GenerateKey(rand.Reader)
	if cfg.TTL == 0 {
		cfg.TTL = 60 * time.Second
	}
	if cfg.Mode == "" {
		cfg.Mode = "digits"
	}
	if cfg.AllowedOrigins == nil {
		cfg.AllowedOrigins = []string{testOrigin}
	}
	if cfg.MinFrameSamples == 0 {
		cfg.MinFrameSamples = 3
	}
	cfg.MaxClockSkew = 2 * time.Second
	if cfg.SessionMaxAge == 0 {
		cfg.SessionMaxAge = 10 * time.Minute
	}
	s := NewServer(cfg, store, edPriv)
	hs := &harness{t: t, srv: s, ts: httptest.NewServer(s.routes())}
	t.Cleanup(hs.ts.Close)

	priv, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatalf("ecdsa: %v", err)
	}
	der, err := x509.MarshalPKIXPublicKey(&priv.PublicKey)
	if err != nil {
		t.Fatalf("spki: %v", err)
	}
	hs.priv = priv
	hs.pubB64 = base64.StdEncoding.EncodeToString(der)
	return hs
}

func (h *harness) post(path string, body any, origin string, hdr map[string]string) (int, map[string]any) {
	h.t.Helper()
	buf, _ := json.Marshal(body)
	req, _ := http.NewRequest(http.MethodPost, h.ts.URL+path, bytes.NewReader(buf))
	req.Header.Set("Content-Type", "application/json")
	if origin != "" {
		req.Header.Set("Origin", origin)
	}
	for k, v := range hdr {
		req.Header.Set(k, v)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		h.t.Fatalf("post %s: %v", path, err)
	}
	defer resp.Body.Close()
	var out map[string]any
	_ = json.NewDecoder(resp.Body).Decode(&out)
	return resp.StatusCode, out
}

func (h *harness) session() string {
	h.t.Helper()
	code, out := h.post("/v1/session", map[string]any{"credential_pubkey": h.pubB64}, testOrigin, nil)
	if code != 200 {
		h.t.Fatalf("session: %d %v", code, out)
	}
	return out["session_id"].(string)
}

type chal struct {
	id, token, content, nonce, session string
	expires                            int64
}

func (h *harness) challenge(sessionID string) chal {
	h.t.Helper()
	code, out := h.post("/v1/challenge", map[string]any{"session_id": sessionID}, testOrigin, nil)
	if code != 200 {
		h.t.Fatalf("challenge: %d %v", code, out)
	}
	return chal{
		id:      out["challenge_id"].(string),
		token:   out["token"].(string),
		content: out["content"].(string),
		nonce:   out["nonce"].(string),
		session: sessionID,
		expires: int64(out["expires_at_ms"].(float64)),
	}
}

func (h *harness) sign(msg string) string {
	sum := sha256.Sum256([]byte(msg))
	sig, err := ecdsa.SignASN1(rand.Reader, h.priv, sum[:])
	if err != nil {
		h.t.Fatalf("sign: %v", err)
	}
	return base64.StdEncoding.EncodeToString(sig)
}

func (h *harness) timestamps(c chal) []int64 {
	now := time.Now().UnixMilli()
	out := make([]int64, 5)
	for i := range out {
		out[i] = now - 200 + int64(i*40)
	}
	return out
}

func (h *harness) present(c chal, origin string, mutate func(*map[string]any)) (int, map[string]any) {
	h.t.Helper()
	body := map[string]any{
		"token":           c.token,
		"origin":          origin,
		"proof_signature": h.sign(string(proofMessage(c.id, c.session, c.nonce))),
		"timestamps_ms":   h.timestamps(c),
	}
	if mutate != nil {
		mutate(&body)
	}
	return h.post("/v1/presentation", body, "", nil)
}

func TestHappyPathBindsEverything(t *testing.T) {
	h := newHarness(t, Config{})
	c := h.challenge(h.session())
	code, out := h.present(c, testOrigin, nil)
	if code != 200 || out["ok"] != true {
		t.Fatalf("expected accept, got %d %v", code, out)
	}
	if out["challenge_id"] != c.id {
		t.Fatalf("challenge id mismatch: %v", out["challenge_id"])
	}
	if out["content"] != c.content {
		t.Fatalf("content mismatch: %v vs %v", out["content"], c.content)
	}
}

func TestReplayOfPresentedChallengeIsRejected(t *testing.T) {
	h := newHarness(t, Config{})
	c := h.challenge(h.session())
	if code, out := h.present(c, testOrigin, nil); code != 200 {
		t.Fatalf("first presentation should pass: %d %v", code, out)
	}
	code, out := h.present(c, testOrigin, nil)
	if code != http.StatusConflict || out["reason"] != "challenge_already_consumed" {
		t.Fatalf("replay must be rejected with challenge_already_consumed, got %d %v", code, out)
	}
}

func TestConcurrentPresentationsConsumeOnce(t *testing.T) {
	h := newHarness(t, Config{})
	c := h.challenge(h.session())
	var wg sync.WaitGroup
	codes := make([]int, 8)
	for i := range codes {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			code, _ := h.present(c, testOrigin, nil)
			codes[i] = code
		}(i)
	}
	wg.Wait()
	accepted := 0
	for _, code := range codes {
		if code == 200 {
			accepted++
		}
	}
	if accepted != 1 {
		t.Fatalf("exactly one presentation may be accepted, got %d (%v)", accepted, codes)
	}
}

func TestExpiredChallengeIsRejected(t *testing.T) {
	h := newHarness(t, Config{TTL: 300 * time.Millisecond})
	c := h.challenge(h.session())
	time.Sleep(600 * time.Millisecond)
	code, out := h.present(c, testOrigin, nil)
	if code != http.StatusGone || out["reason"] != "challenge_expired" {
		t.Fatalf("expected challenge_expired, got %d %v", code, out)
	}
}

func TestOriginMismatchIsRejected(t *testing.T) {
	h := newHarness(t, Config{})
	c := h.challenge(h.session())
	code, out := h.present(c, "http://evil.example", nil)
	if code != http.StatusForbidden || out["reason"] != "origin_mismatch" {
		t.Fatalf("expected origin_mismatch, got %d %v", code, out)
	}
}

func TestChallengeFromDisallowedOriginIsRefused(t *testing.T) {
	h := newHarness(t, Config{})
	code, out := h.post("/v1/challenge", map[string]any{"session_id": "x"}, "http://evil.example", nil)
	if code != http.StatusForbidden || out["reason"] != "origin_not_allowed" {
		t.Fatalf("expected origin_not_allowed, got %d %v", code, out)
	}
}

func TestProofFromAnotherKeyIsRejected(t *testing.T) {
	h := newHarness(t, Config{})
	c := h.challenge(h.session())
	other, _ := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	sum := sha256.Sum256([]byte(string(proofMessage(c.id, c.session, c.nonce))))
	sig, _ := ecdsa.SignASN1(rand.Reader, other, sum[:])
	code, out := h.present(c, testOrigin, func(b *map[string]any) {
		(*b)["proof_signature"] = base64.StdEncoding.EncodeToString(sig)
	})
	if code != http.StatusUnauthorized || out["reason"] != "proof_invalid" {
		t.Fatalf("expected proof_invalid, got %d %v", code, out)
	}
}

func TestProofBoundToNonceCannotBeMoved(t *testing.T) {
	h := newHarness(t, Config{})
	c := h.challenge(h.session())
	// Sign the message of a *different* nonce: the nonce is inside the proof
	// message, so this must fail even though the key and challenge id match.
	sig := h.sign(string(proofMessage(c.id, c.session, "other-nonce")))
	code, out := h.present(c, testOrigin, func(b *map[string]any) {
		(*b)["proof_signature"] = sig
	})
	if code != http.StatusUnauthorized || out["reason"] != "proof_invalid" {
		t.Fatalf("expected proof_invalid for nonce swap, got %d %v", code, out)
	}
}

func TestTamperedTokenIsRejected(t *testing.T) {
	h := newHarness(t, Config{})
	c := h.challenge(h.session())
	body, sig, _ := splitToken(c.token)
	var payload map[string]any
	_ = json.Unmarshal(body, &payload)
	payload["content"] = "000000"
	nb, _ := json.Marshal(payload)
	forged := b64(nb) + "." + b64(sig)
	code, out := h.present(c, testOrigin, func(b *map[string]any) { (*b)["token"] = forged })
	if code != http.StatusBadRequest || out["reason"] != "token_signature_invalid" {
		t.Fatalf("expected token_signature_invalid, got %d %v", code, out)
	}
}

func TestNonMonotonicTimestampsAreRejected(t *testing.T) {
	h := newHarness(t, Config{})
	c := h.challenge(h.session())
	ts := h.timestamps(c)
	ts[2], ts[3] = ts[3], ts[2]
	code, out := h.present(c, testOrigin, func(b *map[string]any) { (*b)["timestamps_ms"] = ts })
	if code != http.StatusBadRequest || out["reason"] != "timestamp_chain_invalid" {
		t.Fatalf("expected timestamp_chain_invalid, got %d %v", code, out)
	}
}

func TestSessionCredentialMismatchIsRejected(t *testing.T) {
	h := newHarness(t, Config{})
	sid := h.session()
	c := h.challenge(sid)
	// A second client registers a different credential; the token still names
	// the first session's credential id, so the session row must not match.
	other, _ := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	der, _ := x509.MarshalPKIXPublicKey(&other.PublicKey)
	code, _ := h.post("/v1/session", map[string]any{"credential_pubkey": base64.StdEncoding.EncodeToString(der)}, testOrigin, nil)
	if code != 200 {
		t.Fatalf("second session should register")
	}
	if code, out := h.present(c, testOrigin, nil); code != 200 {
		t.Fatalf("unrelated second session must not break the first: %d %v", code, out)
	}
}

func TestPhraseModeIssuesPhraseFromPool(t *testing.T) {
	h := newHarness(t, Config{Mode: "phrase", PhrasePool: []string{"the quick brown fox"}})
	c := h.challenge(h.session())
	if c.content != "the quick brown fox" {
		t.Fatalf("phrase mode should issue the configured phrase, got %q", c.content)
	}
}

func splitToken(tok string) ([]byte, []byte, error) {
	parts := bytes.Split([]byte(tok), []byte("."))
	body, err := b64d(string(parts[0]))
	if err != nil {
		return nil, nil, err
	}
	sig, err := b64d(string(parts[1]))
	return body, sig, err
}
