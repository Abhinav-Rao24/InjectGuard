import type { CaptureMetadata, Challenge, Session, Verdict } from './types';

// Where the two services are. Build-time VITE_* variables win, so a static build
// can be pointed anywhere; otherwise the page uses the runtime config the
// challenge service injects at /config.js, which is what lets one service serve
// both the client and the API with no build-time configuration at all. The
// localhost fallback is for `npm run dev`.
type RuntimeConfig = { challengeBase?: string; verifierBase?: string };
const injected = ((globalThis as { __INJECTGUARD__?: RuntimeConfig }).__INJECTGUARD__ ?? {});
const CHALLENGE_BASE = (import.meta.env.VITE_CHALLENGE_BASE as string | undefined) ?? injected.challengeBase ?? '';
const VERIFIER_BASE =
  (import.meta.env.VITE_VERIFIER_BASE as string | undefined) ?? injected.verifierBase ?? 'http://127.0.0.1:8000';

async function post<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = (await res.json()) as T & { reason?: string; detail?: string };
  if (!res.ok) throw new Error(`${res.status} ${json.reason ?? ''} ${json.detail ?? ''}`.trim());
  return json;
}

export const api = {
  async session(pubkeyB64: string): Promise<Session> {
    return post<Session>(`${CHALLENGE_BASE}/v1/session`, {
      credential_pubkey: pubkeyB64,
      client_time_ms: Date.now(),
    });
  },
  async challenge(sessionId: string): Promise<Challenge> {
    return post<Challenge>(`${CHALLENGE_BASE}/v1/challenge`, { session_id: sessionId });
  },
  async verify(meta: CaptureMetadata, media: Blob): Promise<Verdict> {
    const form = new FormData();
    form.append('metadata', JSON.stringify(meta));
    form.append('media', media, 'capture.webm');
    const res = await fetch(`${VERIFIER_BASE}/v1/verify`, { method: 'POST', body: form });
    const json = (await res.json()) as Verdict & { detail?: string };
    if (!res.ok) throw new Error(`${res.status} ${json.detail ?? 'verify failed'}`);
    return json;
  },
};
