"""Platform-independent view of a league.

Deliberately narrow: only what the analysis tools consume. A fuller mapping
across two platforms would be speculative, and the legacy tool dicts remain
the contract for everything that already exists (ADR-0001).

Stat keys are Sleeper's vocabulary; ESPN translates into it (ADR-0003).
"""

from typing import Dict, FrozenSet, List, Literal, Optional

from pydantic import BaseModel, Field

Platform = Literal["sleeper", "espn"]


class NormPlayer(BaseModel):
    """A rostered player, platform-namespaced so ids can never collide."""

    uid: str = Field(..., description="Namespaced id, e.g. 'sleeper:4046'")
    platform: Platform
    platform_player_id: str
    name: str
    position: str
    positions: FrozenSet[str] = Field(
        default_factory=frozenset, description="Fantasy-eligible positions"
    )
    nfl_team: Optional[str] = None
    injury_status: Optional[str] = None
    bye_week: Optional[int] = None


class NormProjection(BaseModel):
    uid: str
    week: int
    stats: Dict[str, float] = Field(default_factory=dict)
    points: Optional[float] = None
    opponent: Optional[str] = None
    on_bye: bool = False


class NormTeam(BaseModel):
    team_id: str
    display_name: str
    owner_name: Optional[str] = None
    starters: List[NormPlayer] = Field(default_factory=list)
    bench: List[NormPlayer] = Field(default_factory=list)
    reserve: List[NormPlayer] = Field(default_factory=list)
    wins: Optional[int] = None
    losses: Optional[int] = None
    points_for: Optional[float] = None
    points_against: Optional[float] = None

    @property
    def all_players(self) -> List[NormPlayer]:
        return [*self.starters, *self.bench, *self.reserve]


class NormScoring(BaseModel):
    stat_weights: Dict[str, float] = Field(default_factory=dict)
    format: str = "std"


class NormLeague(BaseModel):
    platform: Platform
    league_id: str
    name: str
    season: str
    num_teams: int
    roster_slots: List[str] = Field(default_factory=list)
    scoring: NormScoring = Field(default_factory=NormScoring)
    teams: List[NormTeam] = Field(default_factory=list)
