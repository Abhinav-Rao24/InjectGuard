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

## Render (one click)

`render.yaml` declares all three services: the challenge service, the verifier and
the static client. In the Render dashboard, New -> Blueprint, pick the repository,
Apply. Render builds both Docker images, publishes the static site, generates the
shared `VERIFIER_TOKEN` and wires it into both services through `fromService`. The
README has the environment variable tables and the monthly cost of each plan.

The blueprint ships the challenge service on the free plan with an ephemeral state
directory, so its SQLite file and signing key are recreated on every restart. Add a
disk mounted at `/app/state` and move the service to a paid plan if that matters.

## GitHub Pages (client only)

The workflow that builds `capture-client` and publishes it is not in this
repository's history. GitHub refuses a push that adds a file under
`.github/workflows/` unless the token carries Workflows write, and the token used
here does not. Add it once, either through the web UI (Add file, Create new file,
path `.github/workflows/pages.yml`, paste the block below) or with a token that
has that permission.

Set the repository variables `VITE_CHALLENGE_BASE` and `VITE_VERIFIER_BASE` to the
two Render URLs before running it. The client served from Pages is cross-origin to
both services, which is why the origin allowlists above list the Pages URL.

```yaml
name: pages
# Builds the capture client as a static site for GitHub Pages.
#
# The client talks to a challenge service and a verifier that must be reachable at
# build time as VITE_CHALLENGE_BASE and VITE_VERIFIER_BASE. Nothing is deployed by
# this file unless it is merged to main with the two repository variables set.
on:
  workflow_dispatch:
  push:
    branches: [main]
    paths:
      - "capture-client/**"
      - ".github/workflows/pages.yml"

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: true

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: "22"
      - name: Install and build
        working-directory: capture-client
        env:
          VITE_CHALLENGE_BASE: ${{ vars.VITE_CHALLENGE_BASE }}
          VITE_VERIFIER_BASE: ${{ vars.VITE_VERIFIER_BASE }}
        run: |
          npm ci
          npx vite build --outDir dist
      - uses: actions/upload-pages-artifact@v3
        with:
          path: capture-client/dist

  deploy:
    needs: build
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - id: deployment
        uses: actions/deploy-pages@v4
```

## Local, which is what was actually tested

```bash
scripts/dev.sh restart
```

Port 8090 for the challenge service because the build sandbox already uses 8080.
