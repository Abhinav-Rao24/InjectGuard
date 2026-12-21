package main

import (
	"database/sql"
	"errors"
	"sync"
	"time"

	_ "modernc.org/sqlite"
)

// Store keeps session and challenge state, enforces single use atomically, and
// records a decision audit trail containing hashes and reason codes only.
type Store struct {
	db *sql.DB
	mu sync.Mutex
}

var (
	errNotFound  = errors.New("not_found")
	errConsumed  = errors.New("challenge_already_consumed")
	errExpired   = errors.New("challenge_expired")
	errNoSession = errors.New("session_not_found")
)

func OpenStore(path string) (*Store, error) {
	db, err := sql.Open("sqlite", path+"?_pragma=busy_timeout(5000)&_pragma=journal_mode(WAL)")
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)
	s := &Store{db: db}
	schema := []string{
		`CREATE TABLE IF NOT EXISTS sessions(
			session_id TEXT PRIMARY KEY,
			credential_id TEXT NOT NULL,
			pubkey_b64 TEXT NOT NULL,
			created_ms INTEGER NOT NULL)`,
		`CREATE TABLE IF NOT EXISTS challenges(
			challenge_id TEXT PRIMARY KEY,
			session_id TEXT NOT NULL,
			nonce TEXT NOT NULL,
			mode TEXT NOT NULL,
			content TEXT NOT NULL,
			content_hash TEXT NOT NULL,
			origin TEXT NOT NULL,
			credential_id TEXT NOT NULL,
			issued_ms INTEGER NOT NULL,
			expires_ms INTEGER NOT NULL,
			consumed_ms INTEGER NOT NULL DEFAULT 0)`,
		`CREATE TABLE IF NOT EXISTS audit(
			id INTEGER PRIMARY KEY AUTOINCREMENT,
			ts_ms INTEGER NOT NULL,
			challenge_id TEXT NOT NULL,
			session_id TEXT NOT NULL,
			decision TEXT NOT NULL,
			reason_codes TEXT NOT NULL,
			fused_score REAL NOT NULL,
			checks_json TEXT NOT NULL,
			media_sha256 TEXT NOT NULL)`,
	}
	for _, q := range schema {
		if _, err := db.Exec(q); err != nil {
			return nil, err
		}
	}
	return s, nil
}

func (s *Store) Close() error { return s.db.Close() }

func (s *Store) CreateSession(sessionID, credentialID, pubkeyB64 string, createdMS int64) error {
	_, err := s.db.Exec(`INSERT INTO sessions(session_id,credential_id,pubkey_b64,created_ms) VALUES(?,?,?,?)`,
		sessionID, credentialID, pubkeyB64, createdMS)
	return err
}

type sessionRow struct {
	CredentialID string
	PubkeyB64    string
	CreatedMS    int64
}

func (s *Store) GetSession(sessionID string) (sessionRow, error) {
	var r sessionRow
	err := s.db.QueryRow(`SELECT credential_id,pubkey_b64,created_ms FROM sessions WHERE session_id=?`, sessionID).
		Scan(&r.CredentialID, &r.PubkeyB64, &r.CreatedMS)
	if errors.Is(err, sql.ErrNoRows) {
		return r, errNoSession
	}
	return r, err
}

func (s *Store) InsertChallenge(p TokenPayload) error {
	_, err := s.db.Exec(`INSERT INTO challenges(challenge_id,session_id,nonce,mode,content,content_hash,origin,credential_id,issued_ms,expires_ms)
		VALUES(?,?,?,?,?,?,?,?,?,?)`,
		p.ChallengeID, p.SessionID, p.Nonce, p.Mode, p.Content, p.ContentHash, p.Origin, p.CredentialID, p.IssuedAtMS, p.ExpiresAtMS)
	return err
}

// ConsumeChallenge flips the single-use bit and reports which precondition
// failed when it cannot. The UPDATE ... WHERE consumed_ms=0 is the atomic guard:
// exactly one caller can win, so a replayed presentation is rejected by the
// database rather than by a race-prone read-then-write.
func (s *Store) ConsumeChallenge(challengeID string, atMS int64) (int64, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	res, err := s.db.Exec(`UPDATE challenges SET consumed_ms=? WHERE challenge_id=? AND consumed_ms=0`, atMS, challengeID)
	if err != nil {
		return 0, err
	}
	n, err := res.RowsAffected()
	if err != nil {
		return 0, err
	}
	if n == 1 {
		return 0, nil
	}
	var consumed, expires int64
	err = s.db.QueryRow(`SELECT consumed_ms,expires_ms FROM challenges WHERE challenge_id=?`, challengeID).Scan(&consumed, &expires)
	if errors.Is(err, sql.ErrNoRows) {
		return 0, errNotFound
	}
	if err != nil {
		return 0, err
	}
	if consumed != 0 {
		return consumed, errConsumed
	}
	if atMS > expires {
		return 0, errExpired
	}
	return 0, errConsumed
}

type AuditRow struct {
	ChallengeID string  `json:"challenge_id"`
	SessionID   string  `json:"session_id"`
	Decision    string  `json:"decision"`
	ReasonCodes string  `json:"reason_codes"`
	FusedScore  float64 `json:"fused_score"`
	ChecksJSON  string  `json:"checks_json"`
	MediaSHA256 string  `json:"media_sha256"`
}

func (s *Store) InsertAudit(a AuditRow) error {
	_, err := s.db.Exec(`INSERT INTO audit(ts_ms,challenge_id,session_id,decision,reason_codes,fused_score,checks_json,media_sha256)
		VALUES(?,?,?,?,?,?,?,?)`, time.Now().UnixMilli(), a.ChallengeID, a.SessionID, a.Decision, a.ReasonCodes, a.FusedScore, a.ChecksJSON, a.MediaSHA256)
	return err
}
