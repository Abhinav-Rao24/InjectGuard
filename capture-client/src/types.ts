export type Challenge = {
  challenge_id: string;
  token: string;
  mode: 'digits' | 'phrase';
  content: string;
  nonce: string;
  expires_at_ms: number;
  server_time_ms: number;
};

export type Session = {
  session_id: string;
  server_time_ms: number;
  ttl_seconds: number;
};

export type FrameTiming = {
  timestamps_ms: number[];
  media_times_s: number[];
  intervals_ms: number[];
  presented_frames: number;
  dropped_frames: number;
};

export type DeviceReport = {
  video_label: string;
  audio_label: string;
  video_device_id: string;
  audio_device_id: string;
  settings: MediaTrackSettings;
  capabilities: Record<string, unknown>;
  audio_settings: MediaTrackSettings;
};

export type WebRtcReport = {
  dtls_fingerprint: string;
  dtls_state: string;
  inbound_audio: Record<string, unknown>;
  inbound_video: Record<string, unknown>;
};

export type CaptureMetadata = {
  session_id: string;
  challenge_id: string;
  token: string;
  nonce: string;
  origin: string;
  proof_signature: string;
  credential_pubkey: string;
  device: DeviceReport;
  webrtc: WebRtcReport;
  timing: FrameTiming;
  resolution: { width: number; height: number; frame_rate: number };
  duration_ms: number;
  mime_type: string;
  client_time_ms: number;
  user_agent: string;
};

export type Verdict = {
  decision: 'accept' | 'retry' | 'reject';
  fused_score: number;
  reason_codes: string[];
  checks: Record<string, unknown>;
  presentation: Record<string, unknown>;
  latency_ms: number;
};
