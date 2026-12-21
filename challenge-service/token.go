package main

import (
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"time"
)

// TokenPayload is the signed challenge. Everything the verifier later needs to
// decide whether a presentation belongs to this exact session is inside the
// signature: session, nonce, challenge content, origin, credential binding and
// the validity window.
type TokenPayload struct {
	V            int    `json:"v"`
	ChallengeID  string `json:"cid"`
	SessionID    string `json:"sid"`
	Nonce        string `json:"nonce"`
	Mode         string `json:"mode"`
	Content      string `json:"content"`
	ContentHash  string `json:"ch"`
	Origin       string `json:"org"`
	CredentialID string `json:"cred"`
	IssuedAtMS   int64  `json:"iat"`
	ExpiresAtMS  int64  `json:"exp"`
	JTI          string `json:"jti"`
}

func b64(b []byte) string { return base64.RawURLEncoding.EncodeToString(b) }

func b64d(s string) ([]byte, error) { return base64.RawURLEncoding.DecodeString(s) }

func sha256Hex(s string) string {
	sum := sha256.Sum256([]byte(s))
	return hex.EncodeToString(sum[:])
}

func randomToken(n int) (string, error) {
	buf := make([]byte, n)
	if _, err := rand.Read(buf); err != nil {
		return "", err
	}
	return b64(buf), nil
}

// signToken produces base64url(payload) "." base64url(signature).
func signToken(priv ed25519.PrivateKey, p TokenPayload) (string, error) {
	body, err := json.Marshal(p)
	if err != nil {
		return "", err
	}
	sig := ed25519.Sign(priv, body)
	return b64(body) + "." + b64(sig), nil
}

var errBadToken = errors.New("token_signature_invalid")

func verifyToken(pub ed25519.PublicKey, token string) (TokenPayload, error) {
	var p TokenPayload
	parts := strings.Split(token, ".")
	if len(parts) != 2 {
		return p, errBadToken
	}
	body, err := b64d(parts[0])
	if err != nil {
		return p, errBadToken
	}
	sig, err := b64d(parts[1])
	if err != nil {
		return p, errBadToken
	}
	if !ed25519.Verify(pub, body, sig) {
		return p, errBadToken
	}
	if err := json.Unmarshal(body, &p); err != nil {
		return p, errBadToken
	}
	return p, nil
}

// proofMessage is the byte string the client's device credential signs. It binds
// the presentation to the challenge id, the session and the nonce, so a proof
// harvested from one challenge cannot be replayed onto another.
func proofMessage(challengeID, sessionID, nonce string) []byte {
	return []byte(fmt.Sprintf("sbc-v1|%s|%s|%s", challengeID, sessionID, nonce))
}

func nowMS() int64 { return time.Now().UnixMilli() }

func sixDigits() (string, error) {
	buf := make([]byte, 6)
	if _, err := rand.Read(buf); err != nil {
		return "", err
	}
	out := make([]byte, 6)
	for i, b := range buf {
		out[i] = '0' + (b % 10)
	}
	return string(out), nil
}
