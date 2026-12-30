# Strava sync

Runs saved on Strava come into LoopRun by themselves: Strava tells the server (webhook), the worker fetches the
run's GPS track and puts it through the same engine and claim flow as a run recorded in the app.

## How it works

1. **Connect** (You tab, "Connect Strava"): the app asks `POST /v1/strava/connect` for a one-time link and opens
   it (the Strava app when installed, the website otherwise). The runner approves; Strava sends the browser to
   `GET /v1/strava/callback`, which stores the tokens and imports the runs of the last 14 days (at most 30).
2. **New runs**: Strava calls `POST /v1/strava/webhook` with ids only. The server queues the event and answers at
   once (Strava waits 2 seconds at most). The Celery task `looprun.strava_event` fetches the activity and its
   `latlng` and `time` streams and makes a LoopRun run.
3. **Changes**: a new title on Strava renames the run; changing its type away from Run, or deleting it on Strava,
   removes the run from LoopRun. Revoking LoopRun in Strava's settings (or Disconnect in the app) ends the
   connection and removes every imported run. Cells already won stay and fade as usual.

Only Run and TrailRun with GPS are imported (no rides, treadmill, manual entries). One run per Strava activity
(the run id is derived from the activity id). A run the app already recorded for the same time is not imported
again, so the same effort never claims twice.

## Privacy and Strava's rules

Strava's API agreement (effective 1 June 2026) lets an app show a user's Strava data only to that user. So an
imported run is always **private to its owner**: no feed card for anybody else, no shared route, and
`PATCH /runs/{id}` refuses to make it visible (`422 strava_private`). The owner sees the whole route on their run.

Cells on the shared map are seen by everybody. Whether a Strava run may claim cells is a server switch:

- `LOOPRUN_STRAVA_CLAIMS=true` (default): Strava runs claim cells like app runs. Other runners then see those
  cells as yours, which is a picture drawn from your Strava data.
- `LOOPRUN_STRAVA_CLAIMS=false`: Strava runs and their routes are kept for the owner only and claim nothing.

## Server settings (`/opt/looprun/.env`, never in git)

| Setting | |
|---|---|
| `LOOPRUN_STRAVA_CLIENT_ID`, `LOOPRUN_STRAVA_CLIENT_SECRET` | From strava.com/settings/api. Without them the feature is off and the app hides it. |
| `LOOPRUN_DOMAIN` (already set) or `LOOPRUN_PUBLIC_URL` | Public https address; the OAuth return and the webhook live under it. |
| `LOOPRUN_STRAVA_CLAIMS` | See above. |
| `LOOPRUN_STRAVA_VERIFY_TOKEN` | Optional; by default derived from the JWT secret. |
| `LOOPRUN_STRAVA_SUBSCRIPTION_ID` | Optional; when set, events for any other subscription are ignored. |

The deploy workflow (`deploy-branch.yml`) writes the id and secret from the GitHub secrets `STRAVA_CLIENT_ID` and
`STRAVA_CLIENT_SECRET` (environment `aws`) into `.env` over SSH stdin, restarts api and worker, and runs
`python -m app.strava_admin ensure-subscription` (creates Strava's one push subscription per app, once).

## Setting up the Strava app (owner's steps)

1. Strava asks for a paid subscription to create an API app. On strava.com/settings/api create one:
   website `https://13-205-121-177.sslip.io`, **Authorization Callback Domain** `13-205-121-177.sslip.io`.
2. In GitHub: repository Settings > Environments > `aws` > add secrets `STRAVA_CLIENT_ID` and
   `STRAVA_CLIENT_SECRET` (the "Client ID" and "Client Secret" from that page).
3. Deploy. The workflow puts them on the server and registers the webhook.

A new Strava app works for its owner's account only; Strava raises it to 10 athletes on request and to more
after its review.

## Data kept

`strava_connections` (one per user: athlete id, display name, access and refresh tokens, expiry),
`strava_activities` (Strava id -> run id, or "duplicate"). Account deletion removes both.
