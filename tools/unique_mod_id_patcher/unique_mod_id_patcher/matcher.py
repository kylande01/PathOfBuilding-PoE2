from collections.abc import Mapping
from collections import Counter

from .models import (
    BlockAnalysis,
    ExplicitModDiff,
    ModMatch,
    ModMatchStatus,
    ModOccurrence,
    ModStat,
    ModStatChange,
    PatchAnalysis,
    PatchSkipReason,
    SkippedPatchBlock,
    UniqueBlock,
    UniqueDataset,
    UniqueItem,
)
from .unique_lua_loader import (
    applies_to_current_variant,
    find_current_base_types,
    find_mod_occurrences,
    is_historical_variant,
)

def _item_identity(item: UniqueItem) -> tuple[str, str]:
    return (item.name, item.base_type)

def _explicit_stats_by_id(item: UniqueItem) -> dict[str, tuple[ModStat, ...]]:
    explicit = [mod for mod in item.mods if mod.mod_group == "explicit"]

    stats_by_id = {
        mod.mod_id: mod.stats
        for mod in explicit
    }

    if len(stats_by_id) != len(explicit):
        raise ValueError(f"Duplicate explicit modID on {_item_identity(item)!r}")

    return stats_by_id

def compare_explicit_mod_ids(
        previous: UniqueItem,
        current: UniqueItem,
) -> ExplicitModDiff:
    """Compare explicit IDs for two snapshots of the same item"""
    previous_identity = _item_identity(previous)
    current_identity = _item_identity(current)

    if previous_identity != current_identity:
        raise ValueError(
            f"Cannot compare different item identities: "
            f"{previous_identity!r} and {current_identity!r}"
        )

    previous_stats = _explicit_stats_by_id(previous)
    current_stats = _explicit_stats_by_id(current)

    previous_ids = frozenset(previous_stats)
    current_ids = frozenset(current_stats)
    retained_ids = previous_ids & current_ids

    range_changed: set[str] = set()
    stat_changed: set[str] = set()

    for mod_id in retained_ids:
        before = previous_stats[mod_id]
        after = current_stats[mod_id]

        before_ids = Counter(stat.stat_id for stat in before)
        after_ids = Counter(stat.stat_id for stat in after)

        if before_ids != after_ids:
            stat_changed.add(mod_id)
        elif Counter(before) != Counter(after):
            range_changed.add(mod_id)

    changed_ids = range_changed | stat_changed

    change_details = tuple(
        ModStatChange(
            mod_id=mod_id,
            previous_stats=previous_stats[mod_id],
            current_stats=current_stats[mod_id],
        )
        for mod_id in sorted(changed_ids)
    )

    return ExplicitModDiff(
        removed_ids=previous_ids - current_ids,
        added_ids=current_ids - previous_ids,
        retained_ids=retained_ids,
        range_changed_ids=frozenset(range_changed),
        stat_changed_ids=frozenset(stat_changed),
        change_details=change_details,
    )

def index_uniques_by_identity(
        dataset: UniqueDataset,
) -> dict[tuple[str, str], tuple[UniqueItem, ...]]:
    grouped_uniques: dict[
        tuple[str, str],
        list[UniqueItem],
    ] = {}

    for unique in dataset.uniques:
        identity = _item_identity(unique)

        if identity not in grouped_uniques:
            grouped_uniques[identity] = []

        grouped_uniques[identity].append(unique)

    return {
        identity: tuple(uniques)
        for identity, uniques in grouped_uniques.items()
    }


def find_unique_candidates(
        block: UniqueBlock,
        unique_index: dict[
            tuple[str, str],
            tuple[UniqueItem, ...],
        ],
) -> tuple[UniqueItem, ...]:
    possible_base_types = {
        base_type
        for unique_name, base_type in unique_index
        if unique_name == block.name
    }

    current_base_types = find_current_base_types(
        block,
        possible_base_types,
    )

    candidates: list[UniqueItem] = []

    for base_type in current_base_types:
        identity = (block.name, base_type)
        candidates.extend(unique_index.get(identity, ()))

    return tuple(candidates)

def analyze_patch_blocks(
    blocks: tuple[UniqueBlock, ...],
    *,
    previous: UniqueDataset,
    current: UniqueDataset,
) -> PatchAnalysis:
    previous_index = index_uniques_by_identity(previous)
    current_index = index_uniques_by_identity(current)
    previous_names = {name for name, _ in previous_index}
    current_names = {name for name, _ in current_index}

    comparisons: list[tuple[UniqueItem, ExplicitModDiff]] = []
    skipped: list[SkippedPatchBlock] = []

    for block in blocks:
        current_candidates = find_unique_candidates(block, current_index)
        if len(current_candidates) != 1:
            if current_candidates:
                reason = PatchSkipReason.AMBIGUOUS_CURRENT
            elif block.name in current_names:
                reason = PatchSkipReason.CURRENT_BASE_MISMATCH
            else:
                reason = PatchSkipReason.MISSING_CURRENT_NAME

            skipped.append(SkippedPatchBlock(block, reason))
            continue

        current_item = current_candidates[0]
        identity = _item_identity(current_item)
        previous_candidates = previous_index.get(identity, ())
        if len(previous_candidates) != 1:
            if previous_candidates:
                reason = PatchSkipReason.AMBIGUOUS_PREVIOUS
            elif current_item.name in previous_names:
                reason = PatchSkipReason.PREVIOUS_BASE_MISMATCH
            else:
                reason = PatchSkipReason.MISSING_PREVIOUS_NAME

            skipped.append(SkippedPatchBlock(block, reason))
            continue

        diff = compare_explicit_mod_ids(previous_candidates[0], current_item)
        comparisons.append((current_item, diff))

    return PatchAnalysis(tuple(comparisons), tuple(skipped))


def compare_patch_blocks(
    blocks: tuple[UniqueBlock, ...],
    *,
    previous: UniqueDataset,
    current: UniqueDataset,
) -> tuple[tuple[UniqueItem, ExplicitModDiff], ...]:
    return analyze_patch_blocks(
        blocks,
        previous=previous,
        current=current,
    ).comparisons

def find_mod_id_candidates(
        occurrence: ModOccurrence,
        unique: UniqueItem,
        mod_texts: Mapping[str, tuple[str, ...]],
) -> tuple[str, ...]:
    existing_text = mod_texts.get(occurrence.mod_id)

    if existing_text is None:
        return ()

    return tuple(
        candidate_mod.mod_id
        for candidate_mod in unique.mods
        if mod_texts.get(candidate_mod.mod_id) == existing_text
    )


def classify_mod_match(
        occurrence: ModOccurrence,
        candidate_ids: tuple[str, ...],
        *,
        shared_with_legacy: bool = False,
        current_mod_ids: frozenset[str] = frozenset(),
) -> ModMatch:
    if occurrence.mod_id in candidate_ids:
        status = ModMatchStatus.ALREADY_CURRENT
    elif not candidate_ids:
        status = ModMatchStatus.UNRESOLVED
    elif len(candidate_ids) > 1:
        status = ModMatchStatus.AMBIGUOUS
    elif shared_with_legacy:
        status = ModMatchStatus.REQUIRES_VERSION_REVIEW
    elif not current_mod_ids.isdisjoint(candidate_ids):
        status = ModMatchStatus.TARGET_IN_USE
    else:
        status = ModMatchStatus.REPLACEMENT

    return ModMatch(
        occurrence=occurrence,
        status=status,
        candidate_ids=candidate_ids,
    )

def _is_shared_with_legacy(
        block: UniqueBlock,
        occurrence: ModOccurrence,
) -> bool:
    """Check a modifier that already passed the current-item filter"""
    if block.versions:
        if occurrence.version_numbers:
            return len(set(occurrence.version_numbers)) > 1
        return len(block.versions) > 1

    labels = block.variants

    if occurrence.variant_numbers:
        labels = tuple(
            block.variants[n - 1]
            for n in occurrence.variant_numbers
        )
    return any(is_historical_variant(label) for label in labels)

def match_block_mods(
        block: UniqueBlock,
        unique: UniqueItem,
        mod_texts: Mapping[str, tuple[str, ...]],
) -> tuple[ModMatch, ...]:
    occurrences = find_mod_occurrences(
        block,
        known_mod_ids=mod_texts.keys(),
    )

    current_occurrences = tuple(
        occurrence
        for occurrence in occurrences
        if applies_to_current_variant(block, occurrence)
    )

    current_mod_ids = frozenset(
        occurrence.mod_id for occurrence in current_occurrences
    )

    matches: list[ModMatch] = []

    for occurrence in current_occurrences:
        candidate_ids = find_mod_id_candidates(
            occurrence,
            unique,
            mod_texts,
        )
        match = classify_mod_match(
            occurrence,
            candidate_ids,
            shared_with_legacy=_is_shared_with_legacy(block, occurrence),
            current_mod_ids=current_mod_ids,
        )
        matches.append(match)

    return tuple(matches)


def analyze_unique_block(
        block: UniqueBlock,
        unique_index: dict[
            tuple[str, str],
            tuple[UniqueItem, ...],
        ],
        mod_texts: Mapping[str, tuple[str, ...]],
) -> BlockAnalysis:
    unique_candidates = find_unique_candidates(
        block,
        unique_index,
    )

    if len(unique_candidates) == 1:
        mod_matches = match_block_mods(
            block,
            unique_candidates[0],
            mod_texts,
        )
    else:
        mod_matches = ()

    return BlockAnalysis(
        block=block,
        unique_candidates=unique_candidates,
        mod_matches=mod_matches,
    )


def analyze_unique_blocks(
        blocks: tuple[UniqueBlock, ...],
        unique_index: dict[
            tuple[str, str],
            tuple[UniqueItem, ...],
        ],
        mod_texts: Mapping[str, tuple[str, ...]],
) -> tuple[BlockAnalysis, ...]:
    return tuple(
        analyze_unique_block(
            block,
            unique_index,
            mod_texts,
        )
        for block in blocks
    )