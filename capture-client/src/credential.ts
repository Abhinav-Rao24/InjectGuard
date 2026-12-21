// The device credential is an ECDSA P-256 key generated in the browser and
// never leaves it. It plays the binding role a WebAuthn credential plays: the
// server records the public key against the session, and the client signs the
// challenge nonce with the private key at presentation time.

export type Credential = {
  privateKey: CryptoKey;
  pubkeyB64: string;
};

function b64(bytes: ArrayBuffer): string {
  const view = new Uint8Array(bytes);
  let s = '';
  for (let i = 0; i < view.length; i++) s += String.fromCharCode(view[i]);
  return btoa(s);
}

export async function createCredential(): Promise<Credential> {
  const pair = await crypto.subtle.generateKey(
    { name: 'ECDSA', namedCurve: 'P-256' },
    false,
    ['sign', 'verify'],
  );
  const spki = await crypto.subtle.exportKey('spki', pair.publicKey);
  return { privateKey: pair.privateKey, pubkeyB64: b64(spki) };
}

// WebCrypto emits IEEE P1363 (r||s) signatures; Go's ecdsa.VerifyASN1 expects
// DER. Convert rather than change the server contract.
function p1363ToDer(sig: Uint8Array): Uint8Array {
  const r = trim(sig.slice(0, 32));
  const s = trim(sig.slice(32, 64));
  const body = new Uint8Array(2 + r.length + 2 + s.length);
  body[0] = 0x02;
  body[1] = r.length;
  body.set(r, 2);
  body[2 + r.length] = 0x02;
  body[3 + r.length] = s.length;
  body.set(s, 4 + r.length);
  const out = new Uint8Array(2 + body.length);
  out[0] = 0x30;
  out[1] = body.length;
  out.set(body, 2);
  return out;
}

function trim(v: Uint8Array): Uint8Array {
  let i = 0;
  while (i < v.length - 1 && v[i] === 0) i++;
  let out = v.slice(i);
  if (out[0] & 0x80) {
    const padded = new Uint8Array(out.length + 1);
    padded.set(out, 1);
    out = padded;
  }
  return out;
}

export async function signProof(cred: Credential, message: string): Promise<string> {
  const data = new TextEncoder().encode(message);
  const raw = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, cred.privateKey, data);
  return b64(p1363ToDer(new Uint8Array(raw)));
}

export function proofMessage(challengeId: string, sessionId: string, nonce: string): string {
  return `sbc-v1|${challengeId}|${sessionId}|${nonce}`;
}
