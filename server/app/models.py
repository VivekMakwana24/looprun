"""Pydantic request/response models (the contract in docs/CONTRACT.openapi.yaml)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

MAX_MS = 4_102_444_800_000  # year 2100: keeps every integer far inside int64


class UserRef(BaseModel):
    id: str
    name: str


class Session(BaseModel):
    access_token: str
    user: UserRef


class GoogleAuthRequest(BaseModel):
    id_token: str = Field(min_length=1, max_length=8192)


class FixIn(BaseModel):
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False)
    t: int = Field(ge=0, le=MAX_MS)
    acc: float = Field(ge=0, le=100000, allow_inf_nan=False)
    mock: bool = False


class RunUpload(BaseModel):
    id: UUID
    started_at: int = Field(ge=0, le=MAX_MS)
    ended_at: int = Field(ge=0, le=MAX_MS)
    integrity_token: str | None = Field(default=None, max_length=16384)
    # No max_length here on purpose: too many fixes must be HTTP 413, not 422 (checked in the route).
    fixes: list[FixIn]

    @model_validator(mode="after")
    def _times(self) -> RunUpload:
        if self.ended_at < self.started_at:
            raise ValueError("ended_at must not be before started_at")
        return self


class FlagOut(BaseModel):
    code: str
    severity: Literal["hard", "soft"]
    detail: str = ""


class LoopOut(BaseModel):
    cells: int
    area_km2: float


class RunStatus(BaseModel):
    id: str
    status: Literal["processing", "accepted", "pending_review", "rejected"]
    distance_m: float | None = None
    moving_seconds: int | None = None
    loops: list[LoopOut] = []
    cells_claimed: int = 0
    cells_taken_from_others: int = 0
    flags: list[FlagOut] = []


class CellOut(BaseModel):
    id: str
    lat: float
    lng: float
    # Corner points [lat, lng] of the hexagon (D10), so the app draws true cells without an H3 library.
    boundary: list[list[float]] = []
    owner: UserRef | None = None
    mine: bool = False
    hidden: bool = False
    # Only present on the caller's own cells (mine = true): faded power / stored power, 0..1.
    strength: float | None = Field(default=None, ge=0, le=1)


class CellsResponse(BaseModel):
    cells: list[CellOut]


class LeaderboardEntry(BaseModel):
    rank: int
    user: UserRef
    cells: int


class LeaderboardMe(BaseModel):
    # None when the caller holds no cells (not ranked).
    rank: int | None = None
    cells: int = 0


class LeaderboardResponse(BaseModel):
    week: str
    entries: list[LeaderboardEntry]
    # The caller's own place, also when it is below the listed entries (D10).
    me: LeaderboardMe = LeaderboardMe()


class HomeZone(BaseModel):
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False)
    radius_m: float = Field(ge=50, le=1000, allow_inf_nan=False)


class HomeZonesRequest(BaseModel):
    zones: list[HomeZone] = Field(default_factory=list, max_length=5)


class FreezeRequest(BaseModel):
    days: int = Field(ge=0, le=30)


class FreezeStatus(BaseModel):
    freeze_until: int | None = None
    # Whole frozen days (rounded up) inside the last `window_days`, the running freeze included up to now.
    used_days: int = 0
    quota_days: int = 30
    window_days: int = 90


class FreezeResponse(FreezeStatus):
    pass


class MeResponse(BaseModel):
    user: UserRef
    home_zones: list[HomeZone] = []
    freeze: FreezeStatus
    name_hidden: bool = False  # moderation hid the caller's name from others (Phase 1a)


class RenameRequest(BaseModel):
    # Length and characters are checked in the route (422 name_rejected); this only bounds the input size.
    display_name: str = Field(max_length=200)


class RenameResponse(BaseModel):
    user: UserRef


class Profile(BaseModel):
    id: str
    name: str
    cells_held: int
    weekly_rank: int | None
    followers_count: int
    following_count: int
    joined_at: int
    is_me: bool
    is_following: bool
    follows_me: bool


class ReportRequest(BaseModel):
    kind: Literal["run", "cell", "user", "comment", "run_card"]
    target_id: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=500)


class UserListItem(BaseModel):
    id: str
    name: str
    is_following: bool
    follows_me: bool


class UserPage(BaseModel):
    items: list[UserListItem]
    next_cursor: str | None = None


class UserList(BaseModel):
    users: list[UserListItem]


class FollowState(BaseModel):
    is_following: bool
    followers_count: int


class TakenFrom(BaseModel):
    user: UserRef
    cells: int


class RunCard(BaseModel):
    """What a follower (or the owner) may see of an accepted run. Never GPS points, geometry, start or end."""

    id: str
    user: UserRef
    started_at: int
    distance_m: float | None = None
    moving_seconds: int | None = None
    pace_s_per_km: float | None = None
    cells_claimed: int = 0
    cells_taken: int = 0
    taken_from: list[TakenFrom] = []
    taken_from_hidden: int = 0
    loop_count: int = 0
    kudos_count: int = 0
    kudos_by_me: bool = False
    comment_count: int = 0
    status: Literal["processing", "accepted", "pending_review", "rejected"]
    # Design v2 (docs/design/README.md WP3, WP4). Still no GPS: `shape` is relative axial offsets only.
    title: str | None = None
    description: str | None = None
    shape: list[list[int]] = []
    visibility: Literal["private", "followers", "public"] = "followers"
    route_shared: bool = False
    # Where the run came from: recorded in the app, or imported from Strava (docs/STRAVA.md). Strava runs are always
    # private to their owner, and the owner gets their whole route from GET /runs/{id}/route.
    source: Literal["app", "strava"] = "app"


class RunUpdate(BaseModel):
    """PATCH /runs/{id}: any subset. Length and words of title and description are checked in the route (422
    bad_text); these bounds only cap the input size. An empty string clears title or description."""

    title: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=2000)
    visibility: Literal["private", "followers", "public"] | None = None
    route_shared: bool | None = None


class RouteOut(BaseModel):
    """A shared route: [lat, lng] points, first and last 200 m removed, nothing inside the owner's home zones."""

    points: list[list[float]]


class RunPage(BaseModel):
    items: list[RunCard]
    next_cursor: str | None = None


class KudosState(BaseModel):
    kudos_by_me: bool
    kudos_count: int


class CommentRequest(BaseModel):
    # Length and characters are checked in the route (422 bad_text); this only bounds the input size.
    text: str = Field(max_length=5000)


class Comment(BaseModel):
    id: str
    run_id: str
    user: UserRef
    text: str
    created_at: int
    hidden: bool = False
    can_delete: bool


class CommentPage(BaseModel):
    items: list[Comment]
    next_cursor: str | None = None


class BattleCounts(BaseModel):
    taken: int = 0
    lost: int = 0


class BattleSummary(BaseModel):
    days: int = 7
    taken: int
    lost: int
    net: int
    battles: int


class Rival(BaseModel):
    user: UserRef
    taken: int
    lost: int
    net: int
    last_battle_at: int
    is_following: bool


class Rivalry(BaseModel):
    days: int
    rivals: list[Rival]
    unattributed: BattleCounts


class LostCell(BaseModel):
    cell: str
    lat: float
    lng: float
    boundary: list[list[float]]
    lost_at: int
    lost_to: UserRef | None = None


class TakeBack(BaseModel):
    cells: list[LostCell]


class Notification(BaseModel):
    id: str
    type: Literal["cells_taken", "new_follower", "kudos", "comment"]
    created_at: int  # visible_at: when it became visible to the caller
    read: bool
    actor: UserRef | None = None
    cells: int | None = None
    cells_unattributed: int | None = None
    run_id: str | None = None
    comment_id: str | None = None
    comment_preview: str | None = None


class NotificationPage(BaseModel):
    items: list[Notification]
    next_cursor: str | None = None
    unread_count: int


class UnreadCount(BaseModel):
    unread_count: int


class MarkRead(BaseModel):
    ids: list[str] | None = Field(default=None, max_length=100)
    all: bool = False


class BlockPage(BaseModel):
    items: list[UserRef]
    next_cursor: str | None = None
