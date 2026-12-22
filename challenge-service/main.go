package main

import (
	"crypto/ed25519"
	"crypto/rand"
	"crypto/x509"
	"encoding/pem"
	"flag"
	"log"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"
)

func env(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}

func loadOrCreateKey(path string) (ed25519.PrivateKey, error) {
	if data, err := os.ReadFile(path); err == nil {
		block, _ := pem.Decode(data)
		if block == nil {
			return nil, os.ErrInvalid
		}
		key, err := x509.ParsePKCS8PrivateKey(block.Bytes)
		if err != nil {
			return nil, err
		}
		priv, ok := key.(ed25519.PrivateKey)
		if !ok {
			return nil, os.ErrInvalid
		}
		return priv, nil
	}
	_, priv, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		return nil, err
	}
	der, err := x509.MarshalPKCS8PrivateKey(priv)
	if err != nil {
		return nil, err
	}
	if err := os.WriteFile(path, pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: der}), 0o600); err != nil {
		return nil, err
	}
	return priv, nil
}

func main() {
	listen := flag.String("listen", env("LISTEN_ADDR", ":8080"), "listen address")
	stateDir := flag.String("state", env("STATE_DIR", "./state"), "state directory")
	flag.Parse()

	ttlS, _ := strconv.Atoi(env("CHALLENGE_TTL_SECONDS", "60"))
	mode := env("CHALLENGE_MODE", "digits")

	cfg := Config{
		ListenAddr:      *listen,
		AllowedOrigins:  strings.Split(env("ORIGIN_ALLOWLIST", "http://localhost:8090,http://127.0.0.1:8090"), ","),
		AllowEmptyOrig:  env("ALLOW_EMPTY_ORIGIN", "false") == "true",
		TTL:             time.Duration(ttlS) * time.Second,
		SessionMaxAge:   10 * time.Minute,
		Mode:            mode,
		ServiceToken:    env("VERIFIER_TOKEN", ""),
		MaxClockSkew:    2 * time.Second,
		MinFrameSamples: 10,
		// Where the browser should send the recording. Empty means "same origin",
		// which is right when a reverse proxy puts the verifier on this host.
		VerifierBase: env("VERIFIER_BASE", ""),
	}
	if pf := env("PHRASE_POOL_FILE", ""); pf != "" {
		data, err := os.ReadFile(pf)
		if err != nil {
			log.Fatalf("phrase pool: %v", err)
		}
		for _, line := range strings.Split(string(data), "\n") {
			line = strings.TrimSpace(line)
			if line != "" {
				cfg.PhrasePool = append(cfg.PhrasePool, line)
			}
		}
	}
	if err := os.MkdirAll(*stateDir, 0o755); err != nil {
		log.Fatalf("state dir: %v", err)
	}
	priv, err := loadOrCreateKey(*stateDir + "/ed25519.pem")
	if err != nil {
		log.Fatalf("signing key: %v", err)
	}
	store, err := OpenStore(*stateDir + "/challenge.db")
	if err != nil {
		log.Fatalf("store: %v", err)
	}
	defer store.Close()

	srv := NewServer(cfg, store, priv)
	httpSrv := &http.Server{
		Addr:              cfg.ListenAddr,
		Handler:           srv.routes(),
		ReadHeaderTimeout: 5 * time.Second,
	}
	log.Printf("challenge service on %s (mode=%s ttl=%ds origins=%v)", cfg.ListenAddr, cfg.Mode, ttlS, cfg.AllowedOrigins)
	log.Fatal(httpSrv.ListenAndServe())
}
