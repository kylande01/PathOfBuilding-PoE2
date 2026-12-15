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

class PatchSkipReason(Enum):
    MISSING_CURRENT_NAME = "missing_current_name"
    CURRENT_BASE_MISMATCH = "current_base_mismatch"
    AMBIGUOUS_CURRENT = "ambiguous_current"
    MISSING_PREVIOUS_NAME = "missing_previous_name"
    PREVIOUS_BASE_MISMATCH = "previous_base_mismatch"
    AMBIGUOUS_PREVIOUS = "ambiguous_previous"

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
class ExplicitModDiff:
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
class PatchAnalysis:
    comparisons: tuple[tuple[UniqueItem, ExplicitModDiff], ...]
    skipped: tuple[SkippedPatchBlock, ...]

@dataclass(frozen=True)
class PatchWorkflowResult:
    previous_league: str
    current_league: str
    analysis: PatchAnalysis