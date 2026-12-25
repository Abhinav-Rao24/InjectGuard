import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api';
import { prepare, record } from './capture';
import { createCredential, proofMessage, signProof } from './credential';
import type { CaptureMetadata, Challenge, Verdict } from './types';

type Step = 'idle' | 'credential' | 'session' | 'challenge' | 'capture' | 'record' | 'verify' | 'done' | 'error';

const params = new URLSearchParams(location.search);
const AUTO = params.get('auto') === '1';
const DURATION = Number(params.get('duration') ?? 4000);
// Harness mode: the challenge is pre-issued to the harness because the capture
// device is a file chosen before the browser launches. The challenge is still
// server-signed, single-use, origin- and credential-bound.
const PRESET = {
  token: params.get('token') ?? '',
  sid: params.get('sid') ?? '',
  cid: params.get('cid') ?? '',
  nonce: params.get('nonce') ?? '',
  proof: params.get('proof') ?? '',
  content: params.get('content') ?? '',
};
const HAS_PRESET = PRESET.token !== '' && PRESET.sid !== '' && PRESET.cid !== '';

function StepRow({ name, state }: { name: string; state: Step }) {
  return (
    <li className={`step step-${state}`}>
      <span className="dot" />
      {name}
    </li>
  );
}

export default function App() {
  const [step, setStep] = useState<Step>('idle');
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<Verdict[]>([]);
  const videoRef = useRef<HTMLVideoElement>(null);
  const started = useRef(false);

  const run = useCallback(async () => {
    setError(null);
    setVerdict(null);
    try {
      setStep('credential');
      const cred = await createCredential();

      let session = { session_id: PRESET.sid, server_time_ms: Date.now(), ttl_seconds: 60 };
      let ch: Challenge;
      if (HAS_PRESET) {
        ch = {
          challenge_id: PRESET.cid,
          token: PRESET.token,
          mode: 'phrase',
          content: PRESET.content,
          nonce: PRESET.nonce,
          expires_at_ms: Date.now() + 60000,
          server_time_ms: Date.now(),
        };
      } else {
        setStep('session');
        session = await api.session(cred.pubkeyB64);
        setStep('challenge');
        ch = await api.challenge(session.session_id);
      }
      setChallenge(ch);

      setStep('capture');
      const cap = await prepare(DURATION);
      if (videoRef.current) {
        videoRef.current.srcObject = cap.stream;
        await videoRef.current.play().catch(() => {});
      }

      setStep('record');
      const { blob, mimeType } = await record(cap.stream, DURATION);

      setStep('verify');
      const proof = HAS_PRESET
        ? PRESET.proof
        : await signProof(cred, proofMessage(ch.challenge_id, session.session_id, ch.nonce));
      const meta: CaptureMetadata = {
        session_id: session.session_id,
        challenge_id: ch.challenge_id,
        token: ch.token,
        nonce: ch.nonce,
        origin: location.origin,
        proof_signature: proof,
        credential_pubkey: cred.pubkeyB64,
        device: cap.device,
        webrtc: cap.webrtc,
        timing: cap.timing,
        resolution: cap.resolution,
        duration_ms: DURATION,
        mime_type: mimeType,
        client_time_ms: Date.now(),
        user_agent: navigator.userAgent,
      };
      const v = await api.verify(meta, blob);
      cap.stream.getTracks().forEach((t) => t.stop());
      setVerdict(v);
      setHistory((h) => [v, ...h].slice(0, 12));
      setStep('done');
      (window as unknown as Record<string, unknown>).__result = v;
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      setError(message);
      setStep('error');
      (window as unknown as Record<string, unknown>).__result = { error: message };
    }
  }, []);

  useEffect(() => {
    if (AUTO && !started.current) {
      started.current = true;
      void run();
    }
  }, [run]);

  return (
    <main>
      <header>
        <h1>InjectGuard</h1>
        <p className="sub">
          Session-bound capture. A server-signed, single-use challenge tied to this capture session: say
          what the challenge asks for, and the verifier checks the audio, the mouth, the pipeline and the
          artifact together.
        </p>
      </header>

      <section className="grid">
        <div className="panel">
          <h2>Capture</h2>
          <video ref={videoRef} muted playsInline className="preview" />
          {challenge && (
            <div className="challenge">
              <span className="label">Say this out loud</span>
              <strong>{challenge.content}</strong>
              <span className="meta">
                challenge {challenge.challenge_id.slice(0, 8)}
              </span>
            </div>
          )}
          <ol className="steps">
            <StepRow name="Device credential" state={step === 'credential' ? 'credential' : 'idle'} />
            <StepRow name="Session" state={step === 'session' ? 'session' : 'idle'} />
            <StepRow name="Challenge" state={step === 'challenge' ? 'challenge' : 'idle'} />
            <StepRow name="Capture" state={step === 'capture' ? 'capture' : 'idle'} />
            <StepRow name="Record" state={step === 'record' ? 'record' : 'idle'} />
            <StepRow name="Verify" state={step === 'verify' ? 'verify' : 'idle'} />
          </ol>
          {!AUTO && (
            <button onClick={run} disabled={step !== 'idle' && step !== 'done' && step !== 'error'}>
              Start verification
            </button>
          )}
          {error && <p className="error">{error}</p>}
        </div>

        <div className="panel">
          <h2>Decision</h2>
          {!verdict && <p className="muted">No decision yet.</p>}
          {verdict && (
            <>
              <div className={`decision decision-${verdict.decision}`}>{verdict.decision}</div>
              <p className="score">fused score {verdict.fused_score.toFixed(3)} · {verdict.latency_ms} ms</p>
              <h3>Reason codes</h3>
              <ul className="reasons">
                {verdict.reason_codes.length === 0 && <li>none</li>}
                {verdict.reason_codes.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
              <h3>Checks</h3>
              <pre>{JSON.stringify(verdict.checks, null, 1)}</pre>
            </>
          )}
        </div>
      </section>

      {history.length > 0 && (
        <section className="panel wide">
          <h2>This session</h2>
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>decision</th>
                <th>score</th>
                <th>challenge</th>
                <th>reasons</th>
              </tr>
            </thead>
            <tbody>
              {history.map((h, i) => (
                <tr key={i}>
                  <td>{history.length - i}</td>
                  <td className={`decision-${h.decision}`}>{h.decision}</td>
                  <td>{h.fused_score.toFixed(3)}</td>
                  <td>{(h.presentation?.challenge_id as string | undefined)?.slice(0, 8) ?? '-'}</td>
                  <td>{h.reason_codes.join(', ') || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </main>
  );
}
