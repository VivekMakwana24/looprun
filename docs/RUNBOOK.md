# Looprun runbook

Single Lightsail host, Docker Compose, Caddy for HTTPS. Everything below assumes the repo is checked out at `/opt/looprun` and settings live in `/opt/looprun/.env` (gitignored, chmod 600).

Status of this document: written without access to a running host or Docker daemon. Nothing here has been executed yet; treat the first deploy as the test and fix this file with what you learn.

## 1. First-time host setup

1. Create an Ubuntu 22.04/24.04 Lightsail instance (2 GB RAM recommended; 1 GB works: setup-lightsail.sh then writes smaller memory settings into .env, and the swap file covers image builds).
2. Lightsail console: attach a **static IP**, point a DNS A record (for example `api.example.com`) at it.
3. Lightsail firewall: allow TCP 22 (restrict to your IP if you can), 80, 443. Do not open 27017 or 6379.
4. SSH in and run:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/<you>/looprun/main/deploy/setup-lightsail.sh -o setup.sh   # or scp it
   sudo REPO_URL=https://github.com/<you>/looprun.git bash setup.sh
   ```
   For a private repo, create a read-only deploy key on the host (`ssh-keygen -t ed25519`), add the public half under the repo's Settings > Deploy keys, and use the `git@github.com:<you>/looprun.git` URL.
5. Edit `/opt/looprun/.env` (replace every `CHANGE_ME`: the domain and the Google client id). The Mongo password and JWT secret are generated for you (`openssl rand`); the prod compose file refuses to start if either is empty.
6. Add the GitHub Actions deploy key (section 8) to `~/.ssh/authorized_keys` of the deploy user, and note the host key for `LIGHTSAIL_HOST_KEY` (`ssh-keyscan -t ed25519 <host>`).
7. First start: `cd /opt/looprun && docker compose -f docker-compose.prod.yml up -d --build`.

The script is idempotent; re-running it never overwrites `.env`.

## 2. Deploy

Deploys are done by `.github/workflows/deploy.yml`, on a `v*` tag or by hand (Actions > Deploy > Run workflow, choose the ref).

```bash
git checkout main && git pull
git tag v0.1.0 && git push origin v0.1.0
```

The workflow first runs a gate that **refuses to deploy** unless (a) the commit is contained in `origin/main` and (b) `gh run list --workflow ci.yml --commit <sha> --status success` finds a green CI run. If you tag the instant you push, CI may still be running and the gate fails; wait for green and re-run the workflow.

Then it SSHes to the host, runs `git fetch --tags`, `git checkout --detach <sha>` (deploys the exact reviewed commit rather than whatever `git pull` would fetch), and `docker compose -f docker-compose.prod.yml up -d --build --remove-orphans`. Finally it curls `LOOPRUN_HEALTH_URL` with retries and fails the job if unhealthy.

Manual deploy on the host (same thing):
```bash
cd /opt/looprun && git fetch --tags origin && git checkout --detach <sha-or-tag>
docker compose -f docker-compose.prod.yml up -d --build
```

## 3. Rollback

Redeploy an earlier known-good tag or commit. It is on main and had green CI, so the gate lets it through.

- GitHub: Actions > Deploy > Run workflow, select the old tag from the ref dropdown.
- Or on the host: `git checkout --detach v0.0.9 && docker compose -f docker-compose.prod.yml up -d --build`.

Database changes are not rolled back by this. If a release changed data shape, restore from a backup (section 5) after stopping the stack. Prefer additive-only data changes so rollback stays safe.

## 4. Logs, status, restart

```bash
cd /opt/looprun
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f --tail=200 api
docker compose -f docker-compose.prod.yml logs -f --tail=200 worker
docker compose -f docker-compose.prod.yml logs --tail=100 caddy      # certificate problems show here
docker compose -f docker-compose.prod.yml restart api worker
docker compose -f docker-compose.prod.yml down                       # stop all (volumes are kept)
```

The `worker` container also runs the Celery beat scheduler (`-B`), which triggers the stuck-run sweeper every 60 s; look for `beat: Starting...` in its log after a deploy. Never scale `worker` above one container (duplicate beats). `docker compose ps` shows the worker as `healthy` once `celery inspect ping` answers; `unhealthy` means the sweeper is not running either.

Containers use `restart: unless-stopped`, so they come back after a reboot as long as the Docker service is enabled (the setup script does that).

## 4a. Data retention and account deletion (operational facts)

- Raw GPS: accepted runs are deleted right after processing. Held, rejected and processing-error runs keep their points for 30 days (`LOOPRUN_FIXES_RETENTION_DAYS`) via a MongoDB TTL index on `run_fixes.expire_at`. Reports expire after 180 days (TTL index on `reports.expire_at`). The Mongo TTL monitor runs about once a minute, so removal is not instant. Indexes are created at API start-up.
- Changing a retention value does not shorten documents already stored (`expire_at` is written at insert); keep `docs/compliance/privacy-policy.md` in step with any change.
- `DELETE /v1/me` is a resumable two-step flow: the user is marked `deleting` (all other routes answer 403, uploads stop, sockets close), then data is removed, user document last. A lock timeout gives 503 with Retry-After and leaves the user in `deleting`; the same token can call `DELETE /v1/me` again. To find stuck deletions: `db.users.find({deleting: true})`.
- Held runs (hard flags and `implausible_loop`) have no cells and no power until reviewed. There is no review tool; review is manual in MongoDB.
- Backups taken before an expiry or deletion still contain that data for up to 14 days (`deploy/backup.sh`).

Account deletion runs in the request; if it is cut off the account keeps `deleting: true` (sign-in is refused) and the
Celery beat task `looprun.sweep_stuck_deletions` finishes it after `LOOPRUN_STUCK_DELETION_SECONDS` (default 3600) on a
`LOOPRUN_DELETION_SWEEP_INTERVAL_SECONDS` (default 900) schedule.

## 4b. Reverse proxy and logs

`deploy/Caddyfile` limits request bodies to 8 MiB (matching the server's own cap) and writes access logs through a filter that replaces the `token` query parameter and the `Authorization` header with `REDACTED`, so WebSocket `?token=` values and bearer tokens do not reach disk. Validated with `caddy validate` and a local request test (Caddy 2.8.4); not tested behind the real proxy chain. The preferred WebSocket auth is the first message `{"type":"auth","token":...}`, which never appears in a URL.

## 4c. Moderation (Phase 1a)
Reports (`POST /reports`: user, comment, run_card) are handled by hand. Target: answer within 24 hours.
```
docker compose exec api python -m app.moderation reports            # open reports
docker compose exec api python -m app.moderation hide-comment <id>  # also: hide-name <user>, hide-run <run>
docker compose exec api python -m app.moderation unhide-comment <id>  # also unhide-name, unhide-run
docker compose exec api python -m app.moderation dismiss <report_id>
```
`hide-*` resolve the open reports on that target (a hidden name stays hidden when the player renames, until `unhide-name`); `dismiss <report_id>` closes one report without action (`reports --state all --kind comment --limit N` filters the list). Every action is written to
`moderation_log` (OS user, action, target, report ids; deleted after `LOOPRUN_MODERATION_LOG_RETENTION_DAYS`).
Set `LOOPRUN_ADMIN_ENABLED=false` to make the CLI refuse (exit 2). After upgrading an existing database run once:
`docker compose exec api python -m app.backfill_social`.

## 4d. Smoke test and hosted pages

`python3 deploy/smoke.py https://<host>` checks a live server without an account (add `--site` for the legal and deletion
pages). `--dev-login` runs the whole flow (sign-in, run upload, claim, feed, leaderboard, delete) and needs
`LOOPRUN_DEV_AUTH=1`, so use it only against a local or CI stack. The GitHub workflow "Live server check" runs the public checks
from GitHub. Caddy serves `deploy/site/` at `/legal/*`, `/assets/*` and `/delete-account`; everything else goes to the API.

## 5. Backups

`deploy/backup.sh` runs `mongodump --archive --gzip` inside the mongo container and writes `/var/backups/looprun/mongo-<UTC timestamp>.archive.gz`, deleting archives older than 14 days (`KEEP_DAYS`). The setup script installs it as `/etc/cron.d/looprun-backup` (daily 03:15 server time, log in `/var/log/looprun-backup.log`).

Run one now: `sudo /opt/looprun/deploy/backup.sh`

Restore (destructive for the named database):
```bash
cd /opt/looprun
docker compose -f docker-compose.prod.yml exec -T mongo sh -c \
  'mongorestore --uri="mongodb://looprun:${MONGO_INITDB_ROOT_PASSWORD}@localhost:27017/?authSource=admin" --archive --gzip --drop' \
  < /var/backups/looprun/mongo-XXXX.archive.gz
```

**Limitation:** these backups sit on the same disk as the database. If the instance is lost, so are they. Future work: offsite copy (for example `aws s3 cp` to a private S3 bucket, or Lightsail automatic snapshots, which are a cheap stopgap). Redis holds queue state only and is not backed up. Test a restore on a scratch instance before you rely on this.

## 6. Rotating secrets

| Secret | Where | How to rotate |
| --- | --- | --- |
| `LOOPRUN_JWT_SECRET` | `/opt/looprun/.env` | Edit, then `docker compose -f docker-compose.prod.yml up -d` (recreates api/worker). All users are signed out and sign in again. |
| `MONGO_PASSWORD` | `/opt/looprun/.env` | The password is only applied when the data volume is first created. Change it in Mongo first: `docker compose -f docker-compose.prod.yml exec mongo mongosh -u looprun -p --authenticationDatabase admin` then `db.getSiblingDB('admin').changeUserPassword('looprun','<new hex>')`; then edit `.env` and `up -d`. |
| `LOOPRUN_GOOGLE_CLIENT_ID` | `.env` and the app | Only changes if you create a new OAuth client; the app build must match. |
| `LIGHTSAIL_SSH_KEY` | GitHub secret | Generate a new key pair, append the new public key to the host's `authorized_keys`, update the secret, run a deploy, then delete the old public key line. |
| Android keystore | GitHub secrets | See section 9. The upload key can be reset via Play Console support if lost (Play App Signing); keep an offline copy anyway. |

If a secret leaked: rotate it, then check `docker compose ... logs` and Caddy logs for misuse.

## 7. Uptime check (free)

The API exposes `GET /healthz`. Use a free external monitor so you hear about outages from a service outside the host:

- UptimeRobot (free plan: HTTPS monitor, 5-minute interval, email alerts) or Better Stack / Freshping equivalents. Plan limits change; check the current free tier.
- Create an HTTPS monitor for `https://<LOOPRUN_DOMAIN>/healthz`, expect HTTP 200, alert to your email or phone.
- Optional second check on the TLS certificate expiry (Caddy renews automatically; this catches a failed renewal).
- Use the same URL for the GitHub secret `LOOPRUN_HEALTH_URL`.

## 8. GitHub Actions secrets

Settings > Secrets and variables > Actions. The deploy job uses the `production` environment (Settings > Environments); you can add required reviewers there for a manual approval step.

| Secret | Used by | Value |
| --- | --- | --- |
| `LIGHTSAIL_HOST` | deploy | Static IP or hostname of the instance |
| `LIGHTSAIL_USER` | deploy | SSH user (for example `ubuntu`); must be in the `docker` group |
| `LIGHTSAIL_SSH_KEY` | deploy | Private key (full PEM/OpenSSH text) of a key dedicated to deploys. Create with `ssh-keygen -t ed25519 -f looprun_deploy -C github-deploy -N ""`, put `looprun_deploy.pub` on the host, paste `looprun_deploy` into the secret, delete the local copy. |
| `LIGHTSAIL_HOST_KEY` | deploy (**required**; the job fails without it) | Host public key line without the hostname, for example `ssh-ed25519 AAAA...`. Get it with `ssh-keyscan -t ed25519 <host>` from a network you trust. The deploy ssh uses `StrictHostKeyChecking=yes`, so a changed host key (for example after rebuilding the instance) makes the deploy fail until you update this secret. |
| `LOOPRUN_HEALTH_URL` | deploy | `https://<domain>/healthz` |
| `ANDROID_KEYSTORE_B64` | release-android | Base64 of the upload keystore (section 9) |
| `ANDROID_KEYSTORE_PASSWORD` | release-android | Keystore password |
| `ANDROID_KEY_PASSWORD` | release-android | Key password |
| `ANDROID_KEY_ALIAS` | release-android | Key alias (for example `upload`) |

Repository **variables** (not secrets; Settings > Secrets and variables > Actions > Variables), read by `release-android.yml`. The release job fails with a clear message if any is empty; there are no defaults, so a release can never point at the emulator address:

| Variable | Used by | Value |
| --- | --- | --- |
| `API_BASE_URL` | release-android | `https://<domain>` (no trailing path; must start with `https://`) |
| `GOOGLE_SERVER_CLIENT_ID` | release-android | The Google OAuth **web** client id (same value as `LOOPRUN_GOOGLE_CLIENT_ID` on the server) |
| `MAP_STYLE_URL` | release-android | Production MapLibre style URL from your tile provider. The MapLibre demo server (`demotiles.maplibre.org`) is rejected by the job. |
| `MAP_TILE_PROVIDER` | release-android | Name (and host) of the tile provider, shown in the location disclosure; must match the compliance docs. |
| `PRIVACY_POLICY_URL` | release-android | Public `https://` URL of the hosted privacy policy, shown in the app. |

The job also rejects any variable that is empty, starts with `[`, or contains `PLACEHOLDER` / `CHANGE_ME`.

`GITHUB_TOKEN` is provided automatically; the deploy gate uses it with `actions: read`.

## 9. Android release signing

The release workflow `.github/workflows/release-android.yml` (manual trigger) builds a **signed AAB** and uploads it as the workflow artifact `looprun-release-aab`. It does not publish to Google Play; download it and upload it in the Play Console.

Create the upload keystore on your own machine (once). Never commit it:
```bash
keytool -genkeypair -v -keystore upload-keystore.jks -storetype JKS \
  -keyalg RSA -keysize 2048 -validity 10000 -alias upload
base64 -w0 upload-keystore.jks > upload-keystore.b64      # macOS: base64 -i upload-keystore.jks -o upload-keystore.b64
```
Paste the contents of `upload-keystore.b64` into secret `ANDROID_KEYSTORE_B64`, and set the passwords and alias secrets. Store the `.jks` file and passwords in a password manager plus one offline backup, then delete `upload-keystore.b64`. Enrol in **Play App Signing** when creating the app in Play Console: Google holds the real app-signing key and your keystore is only the upload key, which Google can reset if you lose it.

How the workflow signs: `mobile/tool/patch_signing.sh` edits the generated `android/app/build.gradle.kts` (written against the Flutter stable app template as of 2026-11-03) to add a `release` signing config that reads `android/key.properties`, and to point the `release` build type at it. The workflow then writes `android/app/upload-keystore.jks` and `android/key.properties` on the runner only. The job **fails** if the patch anchors are not found in the generated file (a Flutter template change), if the debug signing config is still referenced, or if the finished AAB is not verified by `jarsigner -verify` or carries an "Android Debug" certificate. The script has been tested only against the template text, not by an actual Gradle build; the first real run of the workflow is the real test. Check by hand with `jarsigner -verify -verbose -certs app-release.aab`.

Release job hygiene: third-party actions are pinned by commit SHA (the tag is in a comment; update both together), Flutter is pinned to `3.47.9` in `ci.yml` and `release-android.yml` (change both together and re-run CI), the signing secrets are exposed only to the two steps that use them, and a step fails the job if the merged release manifest has `targetSdkVersion` below 36 (Google Play requires API 36 for new apps and updates, see developer.android.com/google/play/requirements/target-sdk). That step reads `build/app/intermediates/merged_manifests/release` and has not yet run on a real runner; if the path changes, the step fails closed.

Other release steps: bump `version:` in `mobile/pubspec.yaml` (build number must increase on every upload), run the workflow, upload the AAB to the closed test track (see `docs/compliance/closed-test-checklist.md`).

## 10. CI overview

`.github/workflows/ci.yml` runs on every push and PR: Python (ruff, pytest for engine and server; these use `fakeredis` and `mongomock-motor`), Integration (a separate job: `pytest server -m integration` against real `mongo:7` and `redis:7-alpine` service containers; it fails if the test was skipped instead of run), Flutter (bootstrap, pub get, build_runner, analyze, test, debug APK uploaded as `looprun-debug-apk`), Docker (image build, `docker compose config` on both compose files with dummy values; nothing is pushed). Local equivalents: `make lint`, `make test`, `make build`.

## 11. Known gaps

- Server environment variable names (`LOOPRUN_MONGO_URL`, `LOOPRUN_REDIS_URL`, `LOOPRUN_GOOGLE_CLIENT_ID`, `LOOPRUN_JWT_SECRET`, `LOOPRUN_DEV_AUTH`) were checked against `server/app/config.py` by the verifier on 2026-11-03.
- Backups are local only.
- Single host, single instance: a deploy causes a short outage while containers are recreated. There is no automatic rollback after a failed health check.
- The release workflow can be dispatched from any ref and has no CI gate.
- Firebase/Crashlytics and Play Integrity are planned but not in the app yet, so there is no `google-services.json` step.
- See `docs/verification/O1-C1-followups.md` for work owned by the server and mobile lanes.
- Nothing here has been executed against a real GitHub runner, Docker daemon or Lightsail host by the author.
