# Looprun design to build guide (Night Track v2)

Source of truth for the visuals: the **"Looprun app redesign"** canvas (Claude Design), boards 01 to 16 plus the shared
`Dock` component. Build from the canvas, not from the older mockups in this folder. This file says what has to change in
the app, in what order, and how. Every item has an acceptance check.

Status of the evidence: written from reading `mobile/NOTES.md`, `router.dart`, `board_screen.dart`, `docs/CONTRACT.openapi.yaml`,
`docs/PHASE1_SPEC.md` and `server/app/*`. Nothing here was run: the app has not been on a device yet and Flutter only compiles in CI (D4).
The canvas was not visually checked either, so expect small spacing fixes when the first screens are built.

## 1. What changed in the design

| Area | App today | New design |
| --- | --- | --- |
| Navigation | 3 numbered lanes: 1 MAP, 2 BOARD, 3 YOU. Feed and rivals live inside BOARD as tabs. START RUN is a card on the map. | **Start dock**: MAP, FEED, big RUN hex, BOARD, YOU. No numbers. RUN is always one tap away. |
| Feed | A list on the BOARD hub | Its own tab, with a **Discover** mosaic (scroll any direction, snap to centre, pinch to switch to the list) |
| Board | Tabs RANKING / FEED / RIVALS | Ranking only, plus an entry card to Rivals ("3 rivals took cells from you") |
| You | Theme, home zones, rest days, legal | Same, plus a PEOPLE AND RUNS section: My runs, Followers and following, Display name, Blocked people |
| Name change | Dialog | Own page with counter and blocked list (board 16) |
| Report | Dialog | Bottom sheet with reasons and "Also block" (board 14) |
| Inbox bell | On the map header | Same, with an unread badge (kept) |

Boards 09 to 16 are screens the app already has (phase 1a) but the canvas lacked. They are now documented, so work on them is
**alignment**, not new features. Discover is the one genuinely new feature.

## 2. Work packages

Order matters: WP1 first (everything hangs off the shell), WP2 in any order, WP3 to WP5 need server work.

### WP1. Start dock and the four-tab shell (mobile only, ~2 days)

What: replace the lane bar with the dock; add FEED as its own branch; make BOARD ranking-only.

How:
1. `lib/ui/core/start_dock.dart`: new widget `StartDock(current, onSelect, onRun)`. Layout from `Dock.dc.html`: floating bar,
   `left/right 12`, `bottom 16`, height 66, radius 26, surface fill, 1 px line border, shadow. Two tabs left, 84 px gap, two right.
   Centre RUN: 80x88 hexagon (`Path` or `ClipPath`), accent fill, a 9 px stroke in the surface colour behind it to cut the notch,
   pulse ring animation that stops when `MediaQuery.disableAnimations` is true. Active tab: accent 16x3 bar above the icon, accent-text icon, text-colour label.
   Colours only from `context.lr` (the architecture test rejects raw `Color(0x..)`).
2. `router.dart`: `StatefulShellRoute` gets four branches: `/home` (map), `/feed`, `/board`, `/you`. Move `FeedScreen` and the
   `run/:id`, `user/:id`, `search` routes from the board branch to the feed branch. Keep `/home/record` and `/home/run/:id`
   on the root navigator so the dock is hidden during a live run and on results.
3. `HomeShell`: render the dock over the shell (bottom padding on child screens: 100 px). RUN calls the same start path the map's card used
   (`/home/record`); remove the START RUN card from `map_screen.dart` and move its bottom sheet up (centre button stays at `bottom: 232`).
4. `board_screen.dart`: drop the FEED and RIVALS tabs and `board_tab_view_model.dart`. Add the Rivals entry card (uses `GET /battles/summary`)
   linking to `BattlesScreen` as a pushed page `/board/rivals`.
5. Update `mobile/NOTES.md` (it says the feed is not a fourth lane; that reverses) and add decision **D13** to `docs/DECISIONS.md`.

Done when: dock on 4 screens, hidden on run/result/detail pages; widget test taps each tab and RUN; a11y labels ("Start run");
reduced-motion test; all four themes render the dock (Dawn contrast: use `accent-text` for the active icon); `architecture_test` green.

### WP2. Align the existing screens with boards 09 to 16 (mobile only, ~3 days)

| Board | Existing code | Change |
| --- | --- | --- |
| 03 Map | `ui/map/map_screen.dart` | Remove START RUN card; keep fading notice card and bell badge |
| 06 The board | `ui/leaderboard`, `ui/board` | Rivals entry card; "cells to move up a lane" card from leaderboard `me` and the next row |
| 07 You | `ui/profile/profile_screen.dart` | Add PEOPLE AND RUNS list (4 rows with counts); height grows, keep it scrollable |
| 09 Run detail | `ui/feed/run_detail_*` | Hexagon cluster header, "Route hidden" note, kudos and comment buttons with counts, comment input row |
| 10 Runner profile | `ui/people/public_profile_*` | Follow and Block buttons, recent runs list with "Cells only / Route shared" tag, overflow menu to report |
| 11 Rivals and battles | `ui/battles/*` | Header stats (lost / taken back), LOST / WON segmented control, "Take it back" opens the existing `take_back_sheet.dart` |
| 12 Inbox | `ui/inbox/*` | Unread rows tinted, dot, "Mark all read" (`POST /notifications/read`) |
| 13 People | `ui/people/user_list_screen.dart`, `user_search_screen.dart` | One page: search field, FOLLOWERS / FOLLOWING segmented control, follow buttons |
| 14 Report and block | `ui/core/report_dialog.dart` | Bottom sheet, reasons list, "Also block" checkbox (calls report then block) |
| 15 My runs | `ui/history/*` | Mini hex cluster per row, visibility chip (needs WP4) |
| 16 Name and blocked | `ui/profile/rename_*`, `PeopleKind.blocked` | Page with 2 to 20 counter, Save, blocked list with Unblock |

Gaps between design and server (fix the design or the server, decide in section 5):
- Inbox sample row "3 of your cells are fading" is **not a server notification type** (types are `cells_taken`, `new_follower`, `kudos`, `comment`).
  Either derive it on the client from `Cell.strength` (map already counts fading cells) or delete the row from board 12.
- Run detail shows "38 cells"; the card already carries `cells_claimed` and `cells_taken`. The hexagon cluster needs WP3's `shape`.

Done when: each board has a widget test with fakes; golden screenshots optional; the verifier agent compares the screen to the board.

### WP3. Discover feed (new feature, mobile + server, ~1 week)

Behaviour (from board 08): a packed mosaic of tiles with no gaps, open centred, scroll in any direction, **snap to the nearest tile centre**
when scrolling stops, small 3D tilt per tile that follows the scroll, minimap in the corner, DISCOVER / LIST switch, pinch in = list, pinch out = mosaic.

Mobile how:
- Layout is client-side: a repeating 15-tile pattern on a 120 x 150 unit grid (see `Discover.dc.html`, `cards()`), tile spans of 1x1, 2x1, 1x2, 2x2.
- Scrolling: `TwoDimensionalScrollView` (Flutter 3.24+) with a custom `TwoDimensionalChildDelegate` that builds only visible tiles. Do not use a plain `InteractiveViewer`: it does not snap or virtualise.
- Snap: on `ScrollEndNotification` find the tile whose centre is closest to the viewport centre and `animateTo` both axes (180 ms, ease-out).
- Tilt: per visible tile compute offset from viewport centre, apply `Matrix4.identity()..setEntry(3,2,0.00125)..rotateY(..)..rotateX(..)` (max 6 and 4 degrees) in a `Transform` driven by the scroll controllers, no setState per frame.
- Pinch: `RawGestureDetector` with a `ScaleGestureRecognizer`; scale > 1.15 goes to mosaic, < 0.87 goes to list; ignore if the finger count is below 2. The LIST button is the non-gesture path (accessibility).
- Tile content: stats tile (big number), hex-cluster tile (CustomPainter from `shape`), later photo, video, route tiles. Tap opens run detail (board 09).
- Performance: `RepaintBoundary` per tile, cache the hex `Picture`, cap at 60 live tiles, load images at tile size.
- Reduced motion: no tilt, no animated snap.

Server how (additive contract, all behind the publish delay and block rules already in `social.py`):
- `GET /feed/discover?cursor=` returns tiles of the same runs the feed shows (followers only, D12), 15 per page, newest first, same filters as `cards.py`.
- New optional fields on `RunCard`:
  - `title` (<= 60) and `description` (<= 200): written by the runner on the result screen, pass through `profanity.py` and the existing report flow.
  - `shape`: the claimed cells as **relative axial offsets** (`[[q,r],...]`, max 40), no lat, lng or cell ids, home-zone cells already removed by `cards.py`. This keeps the card rule "never carries GPS or geometry".
- With few followers the mosaic is thin: pad the page with the user's own runs and "find runners" tiles; decide in section 5.

Done when: 60 fps on a mid-range phone in profile mode (target, not yet measured), snap lands within 2 px of centre, list mode still works, the privacy checklist in `docs/PHASE1_SPEC.md` is re-run for the new fields.

### WP4. Run visibility and shared routes (server + mobile, ~4 days)

The My runs board shows a chip per run (Followers, Route shared, Private); run detail says "Route hidden". Not in the server today
(`models.py` has no visibility field).
- Server: run field `visibility` in `followers` (default) | `private`; `route_shared` boolean default false. `PATCH /runs/{id}` to change them; `private` removes the run from every other person's feed, cards, battles and notifications (existing predicates in `social.py` gain one more condition); changing back publishes after the normal delay.
- Route sharing, opt-in per run: store a simplified polyline (Douglas-Peucker, 25 m), **trim the first and last 200 m** and drop points inside any of the runner's home zones, serve only to followers after the publish delay. This is the first geometry other people can see, so it needs its own review (the spec said route lines are never shown to others; D12 must be amended).
- Mobile: visibility picker on result screen and in My runs; route tile and map tile in Discover only when `route_shared`.

### WP5. Photos and video tiles (server + mobile, phase 1b, ~2 weeks)

Largest and riskiest; do after WP1 to WP4 ship. D12 says no profile photos so there is no image moderation yet.
- Upload: presigned S3 PUT (images max 5 MB, video max 30 s / 50 MB), content-type allow list, strip EXIF (GPS) on the server or in a Lambda before publishing.
- Moderation: automated scan (for example AWS Rekognition moderation labels) before a media item becomes visible, plus report, hide and the moderation CLI. Google Play user-generated content policy applies (report, block, removal) and the Data safety form must be updated.
- Video: transcode to a 480p MP4 poster + clip (MediaConvert or ffmpeg worker), autoplay muted only when the tile is centred.
- Cost on a 1 GB Lightsail box and free-tier AWS: serve from S3 + CloudFront, do not proxy through the API.

## 3. Contract changes (all additive)

| Endpoint | Change | WP |
| --- | --- | --- |
| `GET /feed/discover` | new, tiles page | 3 |
| `RunCard` | `title`, `description`, `shape`, `visibility`, `route_shared`, later `media[]` | 3, 4, 5 |
| `PATCH /runs/{id}` | new: title, description, visibility, route_shared | 3, 4 |
| `GET /runs/{id}/route` | new: simplified route, followers only, 404 unless shared | 4 |
| `POST /media/uploads`, `POST /media/{id}/complete` | new | 5 |

Every route lists 401, 403, 422 and 429 like the phase 1a routes; `test_every_documented_phase1a_status_code_is_really_returned` must be extended.

## 4. Order and estimate

| Step | Work | Needs | Est. |
| --- | --- | --- | --- |
| 1 | WP1 dock and shell | nothing | 2 d |
| 2 | WP2 screen alignment | WP1 | 3 d |
| 3 | Device test of phase 1a + WP1/2 (checklist: `docs/verification/phase1-device-checklist.md`) | your two phones | 1 d |
| 4 | WP3 Discover, stats + cluster tiles, titles | server fields | 5 d |
| 5 | WP4 visibility, route sharing | privacy review | 4 d |
| 6 | WP5 photos and video | S3, moderation, Play policy | 10 d |

Estimates are for the agent workflow used so far (write, CI, separate verifier), excluding your device testing time.

## 5. Decisions needed from you

1. **Discover content source.** Followers only (current rule, thin mosaic for new users) or also a public opt-in "Share to Discover" per run? Recommendation: followers only for now, pad with your own runs.
2. **Route sharing.** Allow at all? Recommendation: yes, opt-in per run, trimmed ends, followers only (WP4). This reverses D12 for routes.
3. **Photos and video.** Build in this release or defer? Recommendation: defer (WP5), ship stats and cluster tiles first.
4. **"Cells fading" inbox row.** Client-derived (recommended) or removed from the design.
5. **Feed tab name.** FEED (as designed) or DISCOVER.

## 6. How to work on it

1. Change the canvas first when a screen changes, then the code.
2. One work package per branch; each ends with `flutter analyze`, `flutter test` and the server pytest in CI.
3. A separate verifier agent checks each package against the boards before it moves to `accepted` in `docs/BOARD.md`.
4. Add the new items to `docs/BOARD.md` (M4 dock and shell, M5 screen alignment, M6 Discover, S4 visibility and routes, S5 media) and a line to `docs/STATUS.md`.
5. Device test after step 2 and again after step 4. Do not start WP5 before WP1 to WP4 are on a device.
6. The older `*.dc.html` files in this folder are stale. Export the new boards from the canvas into this folder when you want them versioned.

## 7. Risks

- Discover performance on low-end Android (many rotated, painted tiles). Mitigation: virtualised delegate, cached pictures, tilt off when frames drop.
- Privacy: `shape`, routes and media are the first location-related data others can see. Each one needs the K-anonymity, home-zone and delay checks and a reviewer pass before release.
- Moderation load from titles, descriptions, comments and media with a one-person team. Keep the CLI, add rate limits, ship media last.
- Pinch to switch views conflicts with map-like gestures. Keep the LIST / DISCOVER switch visible as the primary control.
