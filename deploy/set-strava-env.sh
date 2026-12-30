#!/usr/bin/env bash
# Writes the Strava app's id and secret into /opt/looprun/.env. Reads two lines on stdin (never as arguments, so
# the secret is not visible in the process list or shell history):
#   LOOPRUN_STRAVA_CLIENT_ID=<digits>
#   LOOPRUN_STRAVA_CLIENT_SECRET=<hex>
# Used by .github/workflows/deploy-branch.yml from the GitHub secrets STRAVA_CLIENT_ID and STRAVA_CLIENT_SECRET.
# Prints only whether something changed.
set -euo pipefail
ENV_FILE="${1:-/opt/looprun/.env}"
[ -f "$ENV_FILE" ] || { echo "no $ENV_FILE"; exit 1; }
id="" secret=""
while IFS= read -r line; do
  case "$line" in
    LOOPRUN_STRAVA_CLIENT_ID=*) id="${line#*=}" ;;
    LOOPRUN_STRAVA_CLIENT_SECRET=*) secret="${line#*=}" ;;
  esac
done
[[ "$id" =~ ^[0-9]{1,12}$ ]] || { echo "STRAVA_CLIENT_ID must be the number from strava.com/settings/api"; exit 1; }
[[ "$secret" =~ ^[A-Za-z0-9]{20,80}$ ]] || { echo "STRAVA_CLIENT_SECRET does not look like a Strava client secret"; exit 1; }
tmp=$(mktemp "$ENV_FILE.XXXXXX")
chmod 600 "$tmp"
grep -v -E '^LOOPRUN_STRAVA_CLIENT_(ID|SECRET)=' "$ENV_FILE" > "$tmp" || true
printf 'LOOPRUN_STRAVA_CLIENT_ID=%s\nLOOPRUN_STRAVA_CLIENT_SECRET=%s\n' "$id" "$secret" >> "$tmp"
if cmp -s "$tmp" "$ENV_FILE"; then
  rm -f "$tmp"; echo "Strava settings unchanged"
else
  mv "$tmp" "$ENV_FILE"; echo "Strava settings written"
fi
