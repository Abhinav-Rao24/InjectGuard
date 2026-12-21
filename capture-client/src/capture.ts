import type { DeviceReport, FrameTiming, WebRtcReport } from './types';

export type Capture = {
  stream: MediaStream;
  device: DeviceReport;
  webrtc: WebRtcReport;
  timing: FrameTiming;
  resolution: { width: number; height: number; frame_rate: number };
};

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function openStream(): Promise<MediaStream> {
  return navigator.mediaDevices.getUserMedia({
    video: { width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 30 } },
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
  });
}

function deviceReport(stream: MediaStream, devices: MediaDeviceInfo[]): DeviceReport {
  const v = stream.getVideoTracks()[0];
  const a = stream.getAudioTracks()[0];
  const vSettings = v ? v.getSettings() : ({} as MediaTrackSettings);
  const aSettings = a ? a.getSettings() : ({} as MediaTrackSettings);
  const caps: Record<string, unknown> = {};
  if (v && 'getCapabilities' in v) {
    try {
      Object.assign(caps, v.getCapabilities() as unknown as Record<string, unknown>);
    } catch {
      /* capability query is optional */
    }
  }
  const videoDevice = devices.find((d) => d.kind === 'videoinput' && d.deviceId === vSettings.deviceId);
  const audioDevice = devices.find((d) => d.kind === 'audioinput' && d.deviceId === aSettings.deviceId);
  return {
    video_label: v?.label ?? videoDevice?.label ?? '',
    audio_label: a?.label ?? audioDevice?.label ?? '',
    video_device_id: vSettings.deviceId ?? '',
    audio_device_id: aSettings.deviceId ?? '',
    settings: vSettings,
    audio_settings: aSettings,
    capabilities: caps,
  };
}

function fingerprintFromSdp(sdp: string): string {
  const line = sdp.split('\r\n').find((l) => l.startsWith('a=fingerprint:'));
  return line ? line.replace('a=fingerprint:', '') : '';
}

// A real loopback peer connection: the local stream is offered to a second
// peer, so the client can report the DTLS fingerprint actually negotiated and
// the RTP counters for the media it is about to submit.
async function loopback(stream: MediaStream): Promise<WebRtcReport> {
  const pc1 = new RTCPeerConnection({ iceServers: [] });
  const pc2 = new RTCPeerConnection({ iceServers: [] });
  pc1.onicecandidate = (e) => e.candidate && pc2.addIceCandidate(e.candidate).catch(() => {});
  pc2.onicecandidate = (e) => e.candidate && pc1.addIceCandidate(e.candidate).catch(() => {});
  stream.getTracks().forEach((t) => pc1.addTrack(t, stream));
  const offer = await pc1.createOffer();
  await pc1.setLocalDescription(offer);
  await pc2.setRemoteDescription(offer);
  const answer = await pc2.createAnswer();
  await pc2.setLocalDescription(answer);
  await pc1.setRemoteDescription(answer);

  const deadline = Date.now() + 4000;
  while (Date.now() < deadline && pc1.connectionState !== 'connected') await sleep(50);

  // Wait until media has actually flowed: a stats snapshot taken immediately
  // after connection reports zero frames and would look like a broken pipeline.
  let inboundAudio: Record<string, unknown> = {};
  let inboundVideo: Record<string, unknown> = {};
  let dtlsState = '';
  for (let attempt = 0; attempt < 20; attempt++) {
    const snap = await pc2.getStats();
    snap.forEach((r) => {
      const row = r as unknown as Record<string, unknown>;
      if (r.type === 'inbound-rtp' && row.kind === 'video') inboundVideo = row;
      if (r.type === 'inbound-rtp' && row.kind === 'audio') inboundAudio = row;
      if (r.type === 'transport') dtlsState = String(row.dtlsState ?? '');
    });
    if (Number(inboundVideo.framesReceived ?? 0) > 0) break;
    await sleep(100);
  }
  // Inbound RTP counters live on the receiving side of the loopback.
  const stats = await pc2.getStats();
  stats.forEach((r) => {
    if (r.type === 'inbound-rtp') {
      const row = r as unknown as Record<string, unknown>;
      if (row.kind === 'audio') inboundAudio = row;
      if (row.kind === 'video') inboundVideo = row;
    }
    if (r.type === 'transport') {
      dtlsState = String((r as unknown as Record<string, unknown>).dtlsState ?? '');
    }
  });
  const report: WebRtcReport = {
    dtls_fingerprint: fingerprintFromSdp(pc1.localDescription?.sdp ?? ''),
    dtls_state: dtlsState || pc1.connectionState,
    inbound_audio: inboundAudio,
    inbound_video: inboundVideo,
  };
  pc1.close();
  pc2.close();
  return report;
}

export async function prepare(durationMs: number): Promise<Capture> {
  const stream = await openStream();
  const devices = await navigator.mediaDevices.enumerateDevices();
  const device = deviceReport(stream, devices);
  const webrtc = await loopback(stream);

  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  // The element has to be in the document and composited, otherwise headless
  // Chromium never presents frames and requestVideoFrameCallback never fires.
  video.style.cssText = 'position:fixed;left:0;bottom:0;width:320px;height:240px;opacity:0.01;pointer-events:none';
  document.body.appendChild(video);
  video.srcObject = stream;
  await video.play().catch(() => {});

  const timestamps: number[] = [];
  const mediaTimes: number[] = [];
  let presented = 0;
  let dropped = 0;
  const anyVideo = video as HTMLVideoElement & {
    requestVideoFrameCallback?: (cb: (now: number, meta: { mediaTime: number; presentedFrames: number }) => void) => number;
  };

  const started = performance.now();
  if (anyVideo.requestVideoFrameCallback) {
    await new Promise<void>((resolve) => {
      const tick = (_now: number, meta: { mediaTime: number; presentedFrames: number }) => {
        timestamps.push(Date.now());
        mediaTimes.push(meta.mediaTime);
        presented = meta.presentedFrames;
        if (performance.now() - started < durationMs) anyVideo.requestVideoFrameCallback!(tick);
        else resolve();
      };
      anyVideo.requestVideoFrameCallback!(tick);
      setTimeout(resolve, durationMs + 2000);
    });
  } else {
    await sleep(durationMs);
  }

  const intervals: number[] = [];
  for (let i = 1; i < timestamps.length; i++) intervals.push(timestamps[i] - timestamps[i - 1]);
  const settings = stream.getVideoTracks()[0]?.getSettings() ?? {};
  const resolution = {
    width: Number(settings.width ?? 0),
    height: Number(settings.height ?? 0),
    frame_rate: Number(settings.frameRate ?? 0),
  };
  video.remove();
  const timing: FrameTiming = {
    timestamps_ms: timestamps,
    media_times_s: mediaTimes,
    intervals_ms: intervals,
    presented_frames: presented,
    dropped_frames: dropped,
  };
  return { stream, device, webrtc, timing, resolution };
}

export async function record(stream: MediaStream, durationMs: number): Promise<{ blob: Blob; mimeType: string }> {
  const mime = MediaRecorder.isTypeSupported('video/webm;codecs=vp8,opus')
    ? 'video/webm;codecs=vp8,opus'
    : 'video/webm';
  const rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 1_500_000 });
  const chunks: BlobPart[] = [];
  rec.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data);
  const done = new Promise<void>((resolve) => (rec.onstop = () => resolve()));
  rec.start(200);
  await sleep(durationMs);
  rec.stop();
  await done;
  return { blob: new Blob(chunks, { type: mime }), mimeType: mime };
}
