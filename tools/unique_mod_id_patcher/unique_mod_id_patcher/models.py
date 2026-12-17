from enum import Enum
from dataclasses import dataclass
from pathlib import Path


class ModMatchStatus(Enum):
    ALREADY_CURRENT = "already_current"
    REPLACEMENT = "replacement"
    REQUIRES_VERSION_REVIEW = "requires_version_review"
    TARGET_IN_USE = "target_in_use"
    UNRESOLVED = "unresolved"
    AMBIGUOUS = "ambiguous"

class RangeVerdict(Enum):
    CONFIRMED = "confirmed"
    UNCHANGED = "unchanged"
    REVIEW = "review"

class ImplicitVerdict(Enum):
    CHARM_SLOT_REVIEW = "charm_slot_review"
    MATCH = "match"
    MISMATCH = "mismatch"
    UNKNOWN = "unknown"

class ImplicitResolution(Enum):
    UNRESOLVED = "unresolved"
    KEEP_LUA = "keep_lua"
    USE_JSON = "use_json"
    USE_BINARY = "use_binary"

class PatchSkipReason(Enum):
    MISSING_CURRENT_NAME = "missing_current_name"
    CURRENT_BASE_MISMATCH = "current_base_mismatch"
    AMBIGUOUS_CURRENT = "ambiguous_current"
    MISSING_PREVIOUS_NAME = "missing_previous_name"
    PREVIOUS_BASE_MISMATCH = "previous_base_mismatch"
    AMBIGUOUS_PREVIOUS = "ambiguous_previous"

@dataclass(frozen=True)
class ModCatalog:
    texts: dict[str, tuple[str, ...]]
    desecrated_ids: frozenset[str]

@dataclass(frozen=True)
class ModStat:
    stat_id: str
    minimum: float
    maximum: float

@dataclass(frozen=True)
class UniqueMod:
    mod_group: str
    mod_id: str
    stats: tuple[ModStat, ...]

@dataclass(frozen=True)
class UniqueItem:
    name: str
    base_type: str
    vestigial_observed: bool
    mods: tuple[UniqueMod, ...]

@dataclass(frozen=True)
class ModStatChange:
    mod_id: str
    previous_stats: tuple[ModStat, ...]
    current_stats: tuple[ModStat, ...]

@dataclass(frozen=True)
class ModDiff:
    removed_ids: frozenset[str]
    added_ids: frozenset[str]
    retained_ids: frozenset[str]
    range_changed_ids: frozenset[str]
    stat_changed_ids: frozenset[str]
    change_details: tuple[ModStatChange, ...]

    @property
    def has_changes(self) -> bool:
        return bool(self.removed_ids or self.added_ids or self.change_details)

@dataclass(frozen=True)
class UniqueDataset:
    league_name: str
    uniques: tuple[UniqueItem, ...]


@dataclass(frozen=True)
class UniqueBlock:
    name: str
    start_line: int
    lines: tuple[str, ...]
    variants: tuple[str, ...]
    versions: tuple[str, ...] = ()
    source_path: Path | None = None


@dataclass(frozen=True)
class ModOccurrence:
    line_number: int
    raw_line: str
    mod_id: str
    id_start_index: int
    id_end_index: int
    variant_numbers: tuple[int, ...]
    version_numbers: tuple[int, ...] = ()
    mod_group: str = "explicit"


@dataclass(frozen=True)
class ModMatch:
    occurrence: ModOccurrence
    status: ModMatchStatus
    candidate_ids: tuple[str, ...]

@dataclass(frozen=True)
class BlockAnalysis:
    block: UniqueBlock
    unique_candidates: tuple[UniqueItem, ...]
    mod_matches: tuple[ModMatch, ...]

@dataclass(frozen=True)
class SkippedPatchBlock:
    block: UniqueBlock
    reason: PatchSkipReason

@dataclass(frozen=True)
class ItemComparison:
    block: UniqueBlock
    previous: UniqueItem
    current: UniqueItem
    explicit_diff: ModDiff
    implicit_diff: ModDiff
    implicit_id_verdict: ImplicitVerdict = ImplicitVerdict.UNKNOWN
    version_preview: tuple[str, ...] | None = None
    base_implicit_ids: tuple[str, ...] | None = None

    @property
    def has_changes(self) -> bool:
        return (
            self.previous.base_type != self.current.base_type
            or self.explicit_diff.has_changes
            or self.implicit_diff.has_changes
        )
    @property
    def requires_implicit_review(self) -> bool:
        return self.implicit_id_verdict in (
            ImplicitVerdict.MISMATCH,
            ImplicitVerdict.CHARM_SLOT_REVIEW,
            ImplicitVerdict.UNKNOWN,
        )

@dataclass(frozen=True)
class BaseMigrationReview(ItemComparison):
    @property
    def diff(self) -> ModDiff:
        """Keep the existing report's explicit-only view"""
        return self.explicit_diff

@dataclass(frozen=True)
class PatchAnalysis:
    exact_matches: tuple[ItemComparison, ...]
    skipped: tuple[SkippedPatchBlock, ...]
    migration_reviews: tuple[BaseMigrationReview, ...]

    @property
    def comparisons(self) -> tuple[tuple[UniqueItem, ModDiff], ...]:
        """Keep the existing report's explicit-only view"""
        return tuple(
            (match.current, match.explicit_diff)
            for match in self.exact_matches
        )

@dataclass(frozen=True)
class PatchWorkflowResult:
    previous_league: str
    current_league: str
    analysis: PatchAnalysis
    reviewed_blocks: tuple[BlockAnalysis, ...] = ()