# Deploy path

Nothing here has been executed. The build machine has no Docker daemon and no
cloud account, so this is a written path, not a tested one.

## What has to be true first

- The verifier needs the Vosk model (68 MB) and four small JSON models. They are
  not in the image; mount or bake them, and point the `*_MODEL` variables at them.
- The challenge service must allow the origin the client is served from, in
  `ORIGIN_ALLOWLIST`, or every session request is refused with
  `origin_not_allowed`. That check is deliberate and is what makes the binding
  meaningful.
- `VERIFIER_TOKEN` must match between the two services; it is the only credential
  on the service-to-service call.

## Render (two services)

`render.yaml` declares both. The challenge service keeps SQLite on a 1 GB disk at
`/data`; the verifier is stateless apart from its models.

## GitHub Pages (client only)

`.github/workflows/pages.yml` builds `capture-client` and publishes it. Set the
repository variables `VITE_CHALLENGE_BASE` and `VITE_VERIFIER_BASE` to the two
Render URLs before running the workflow. The client served from Pages is
cross-origin to both services, which is why the origin allowlists above list the
Pages URL.

## Local, which is what was actually tested

```bash
scripts/dev.sh restart
```

Port 8090 for the challenge service because the build sandbox already uses 8080.
