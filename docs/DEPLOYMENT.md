# Deployment and portfolio demo

Two deliberately separate deployment targets:

| Target | Exposure | Inference/data | Status |
| --- | --- | --- | --- |
| Private single-node application | Loopback, SSH tunnel or trusted private network | Authenticated telemetry, incident workflows and configured AI | Phase 6 hosted Docker smoke passed; Phase 7 hosted verification and optional private TLS pending |
| Public portfolio | Static GitHub Pages, if eligible for free use | Interactive deterministic simulated session; no credentials, backend or model calls | Phase 6 published; Phase 7 locally built, updated publication pending |

Do not publish the privileged live application to the open internet. No cloud
account, paid instance, managed database or billing-enabled AI is required for
the static demo. Free hosting quotas and repository eligibility can change;
do not enable billing to deploy this project.

## Static demo (lightweight public option)

Run from the repository root using Node.js 24 and Python:

```sh
npm --prefix frontend ci
npm --prefix frontend run build:demo
python -m http.server 8090 --bind 127.0.0.1 --directory frontend/dist-demo
```

Open http://127.0.0.1:8090 and stop the server with Ctrl+C. This builds the
separate static entry, not the live application. Phase 7 uses the shared product
workspace with an in-memory deterministic adapter and committed synthetic
scenario templates. Start, replay, reset, inspection, mock analysis and review
are session-only; reload clears changes. Historical evaluation and benchmark
reports are packaged locally. The previous sanitized Phase 6 smoke snapshot
remains archived, not a live API. The demo has no credentials or model keys.
Phase 6 Pages deployment confirmed:
[Public demo](https://tejahk.github.io/AI-Incident-Triage/)
([deployment run 50661291497](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50661291497)).
Phase 7 must be published separately before the hosted URL is updated.

To publish only the static artifact:

1. Push the reviewed commit to main. Confirm the repository is eligible for
   free [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/about-github-pages)
   (for GitHub Free, public repositories are supported). Do not purchase a plan,
   change repository visibility or enable billing to obtain Pages.
2. Repository **Settings > Pages > Build and deployment**: choose **GitHub
   Actions** as source. If Pages is unavailable under the current plan, use the
   local static preview and screenshots rather than paying.
3. **Actions > Publish static portfolio demo > Run workflow** on main. The
   serverless build job uploads only `frontend/dist-demo`; deployment job has
   scoped Pages permissions. It does not receive operator or AI secrets.
4. After a successful deployment, copy the actual URL from the github-pages
   deployment and enforce HTTPS in Pages settings where available. Verify it
   opens on desktop and mobile without requiring credentials. Do not publish
   a guessed URL as a live demo.

The demo has a restrictive meta CSP including `connect-src 'none'`. GitHub
Pages controls its own HTTP headers; meta CSP cannot enforce frame-ancestors.
The live application is never hosted by this workflow.

## Private app (local or existing authorized host)

Requirements: Docker Engine/Desktop with Compose v2, a persistent local disk,
and a host you control. No new paid infrastructure is provisioned. Keep ports
5432 and 8000 unpublished; Compose binds only 127.0.0.1:8080. If another project
already owns port 8080, stop only that project with permission or choose an
isolated host. Do not overwrite existing data or credentials.

For a **new** deployment in a fresh project, from the repository root
(PowerShell or bash):

```sh
python scripts/create_private_env.py --output .env.private
docker compose -p triage-private --env-file .env.private -f compose.yaml -f deploy/compose.private.yaml config --quiet
docker compose -p triage-private --env-file .env.private -f compose.yaml -f deploy/compose.private.yaml up -d --build
docker compose -p triage-private --env-file .env.private -f compose.yaml -f deploy/compose.private.yaml ps -a
```

Verify the one-shot migrate container exited 0 and
http://127.0.0.1:8080/api/health returns connected. Open the UI, select Incidents,
and enter the private `OPS_SIMULATED_TOKEN` locally. The fresh environment has
no real credentials or provider keys, and uses deterministic mock analysis.
A fresh database has no incident records until authorized telemetry arrives.
The overlay adds non-root process no-new-privileges restrictions where
applicable, init/restart handling, capped container logs, web readiness
dependency, and API access-log suppression to avoid storing query strings.
The base images already run the application as non-root. The overlay keeps the
same port and named database volume. Defaults from the generator are deliberately
small (one API, one each worker/detector/analysis, pool 4, 8 inflight,
25 requests/s); they are configuration choices, **not measured capacity**.

For an **existing** deployment use its original project name, database volume
and private env file in place of the above; never generate a new password for
an existing PostgreSQL volume. Back up before upgrade. Stop a normal private
deployment with the same Compose arguments and `down`, never `down -v`.

### Secrets and access

- The generator creates a new ignored env file exclusively, with random
  independent 256-bit hex credentials and mode 0600 on POSIX. On Windows use a
  user-only NTFS ACL or a trusted private directory; POSIX modes do not enforce
  a Windows ACL. Never share the env file, paste its contents into chat or
  commit it. Blank credentials disable the role. Collector and operator tokens
  must be unique across all roles and origins; duplicate authorization headers
  or a shared matching credential fail closed.
- The API receives no model API keys. Only the analysis worker receives
  configured keys. Mock is the safe demo default; Gemini remains simulated-only
  and must use explicitly authorized, billing-disabled access. No external
  provider should be configured for a public demo. Keep AI_ALLOW_REAL=false.
- Compose env values remain visible to trusted host/Docker administrators.
  Do not print `docker compose config` (use `config --quiet`), inspect
  environment dumps, include secrets in shell command arguments, screenshots
  or query strings. Environment variables in the invoking shell can override
  the supplied env file; use a clean shell. No managed secret vault is
  integrated. Rotate leaked role tokens by changing them privately, recreating
  the API, and updating the relevant clients. Rotate the existing database
  password with a coordinated PostgreSQL role change; changing an env file
  alone does not update an existing DB.
- Shared scoped credentials identify origin/role, not individual people.
  Never share them with visitors. Require a trusted private network, host
  firewall and restricted system account. There is no individual SSO/RBAC,
  MFA, retention automation or independent security audit.

### TLS readiness

For direct private remote access, prefer SSH forwarding to the loopback-bound
web service (run on the client; change user and host):

```sh
ssh -N -L 18080:127.0.0.1:8080 user@private-host
```

Then open http://127.0.0.1:18080. Verify the SSH server key and use key-based
access. No public app port is necessary. Native collectors require HTTPS for
remote URLs; use the local endpoint or a trusted TLS-terminated private
endpoint.

If a trusted VPN/private hostname needs HTTPS, the commented
[example Caddyfile](../deploy/Caddyfile.example) is an optional host reverse
proxy template. Replace both reserved placeholders with your private DNS name
and VPN/private interface address. Firewall HTTP/HTTPS to trusted clients
only, keep the backend loopback binding, validate the proxy configuration,
and use its internal CA certificate securely installed on each trusted client.
For an already installed trusted Caddy service with the edited config:
`caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile`, then
`sudo systemctl reload caddy`. On an authorized client validate with
`curl --cacert /path/to/trusted-ca.crt https://your-private-name/api/health`.
Never disable certificate verification. Caddy's internal CA is not a public
trusted certificate; do not use this template on the open internet. Verify
certificate hostname, trust chain, redirect/HTTPS behavior and HSTS before
sending credentials. Actual Caddy/TLS startup and external reachability have
not been verified here; do not claim deployed HTTPS. Public static Pages uses
its platform-managed HTTPS separately.

### Backup and recovery

Keep encrypted backups off the host with restricted access; data can contain
private telemetry. For a generated private project, after checking the project
name and database, one example (works with binary files across shells):

```sh
docker compose -p triage-private --env-file .env.private -f compose.yaml -f deploy/compose.private.yaml exec -T db pg_dump -U triage -d triage -Fc -f /tmp/triage.backup
docker compose -p triage-private --env-file .env.private -f compose.yaml -f deploy/compose.private.yaml cp db:/tmp/triage.backup ./triage.backup
docker compose -p triage-private --env-file .env.private -f compose.yaml -f deploy/compose.private.yaml exec -T db rm -f /tmp/triage.backup
```

Move the backup into protected storage, verify integrity and test restore to
a separate disposable database before relying on it. Do not copy live
PostgreSQL files or delete retained queue/dead jobs. No automated backups,
restore drill, HA, disk quota, retention policy or public operational SLA is
claimed.

## Reproduce the bounded end-to-end verification

Prefer the **Deployment smoke** manual GitHub Actions workflow on main, using
an eligible free runner. It builds a new isolated Compose stack with temporary
credentials, mock AI, three simulated observations, no external service or
load test. It verifies actual HTTP workflow, database reconciliation, Nginx
security headers and browser views. A successful run exports sanitized JSON
and desktop/mobile screenshots as artifacts, then removes only that disposable
project and its volume. The workflow was prepared but has not run at this
checkpoint; no new hosted result is claimed.

Optional local verification only on a fresh isolated stack when the host can
support it; never use the populated instance. Use generator
`python scripts/create_private_env.py --smoke --output .env.smoke` (temporary
real-operator scope only for a negative cross-origin check), a separate
Compose project `triage-phase6-smoke` and empty volume, then:

```sh
docker compose -p triage-phase6-smoke --env-file .env.smoke -f compose.yaml -f deploy/compose.private.yaml up -d --build
python scripts/smoke_workflow.py --env-file .env.smoke --confirm-disposable --output smoke-workflow.json
```

For the SQL check, run one of the following:

Bash:

```sh
docker compose -p triage-phase6-smoke --env-file .env.smoke -f compose.yaml -f deploy/compose.private.yaml exec -T db psql -v ON_ERROR_STOP=1 -U triage -d triage < deploy/smoke-reconcile.sql
```

PowerShell:

```powershell
Get-Content -Raw deploy/smoke-reconcile.sql | docker compose -p triage-phase6-smoke --env-file .env.smoke -f compose.yaml -f deploy/compose.private.yaml exec -T db psql -v ON_ERROR_STOP=1 -U triage -d triage
```
 The smoke requires healthy startup, the actual
configured provider is mock, fresh records and an unused output path.
It rejects non-loopback targets and checks no-store response headers.
The output contains only the synthetic fixture and evidence-linked mock
result. No heavy load, billing or genuine model request is made.

Use `docker compose -p triage-phase6-smoke --env-file .env.smoke -f compose.yaml -f deploy/compose.private.yaml down -v`
**only after confirming this uniquely named disposable project**. Remove
`.env.smoke` privately. Do not delete any real database. For browser capture
on an isolated stack, build/serve the static demo on port 8090, install
Playwright 1.62.0 and Chromium, then
`python scripts/capture_smoke.py --env-file .env.smoke --confirm-disposable --output smoke-reports/screenshots`.
The capture never sends credentials to the static demo.

For Phase 7, on a fresh or Phase 6-smoke disposable mock-only stack, run:

```sh
python scripts/verify_phase7.py --env-file .env.smoke --confirm-disposable --output smoke-reports/phase7
```

The browser check generates only five live simulator runs (35 synthetic
events); it refuses remote targets. Do not run this against shared/private
production records. Reconcile with the simulator-specific SQL gate in
`deploy/simulator-reconcile.sql`, then remove only the disposable project.
