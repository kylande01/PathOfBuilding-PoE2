import re
from dataclasses import replace
from collections.abc import Mapping
from collections import Counter

from .models import (
    ImplicitVerdict,
    BaseMigrationReview,
    BlockAnalysis,
    ItemComparison,
    ModDiff,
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

UniqueIndex = Mapping[tuple[str, str], tuple[UniqueItem, ...]]

def _item_identity(item: UniqueItem) -> tuple[str, str]:
    return (item.name, item.base_type)

def _stats_by_id(
    item: UniqueItem,
    mod_group: str,
) -> dict[str, tuple[ModStat, ...]]:
    stats_by_id: dict[str, tuple[ModStat, ...]] = {}

    for mod in item.mods:
        if mod.mod_group != mod_group:
            continue

        if mod.mod_id in stats_by_id:
            raise ValueError(
                f"Duplicate {mod_group} modID {mod.mod_id!r} "
                f"on {_item_identity(item)!r}"
            )

        stats_by_id[mod.mod_id] = mod.stats

    return stats_by_id

def _validate_same_identity(
    previous: UniqueItem,
    current: UniqueItem,
) -> None:
    previous_identity = _item_identity(previous)
    current_identity = _item_identity(current)

    if previous_identity != current_identity:
        raise ValueError(
            f"Cannot compare different item identities: "
            f"{previous_identity!r} and {current_identity!r}"
        )


def compare_explicit_mod_ids(
    previous: UniqueItem,
    current: UniqueItem,
) -> ModDiff:
    _validate_same_identity(previous, current)
    return _compare_mods(previous, current, mod_group="explicit")


def compare_implicit_mod_ids(
    previous: UniqueItem,
    current: UniqueItem,
) -> ModDiff:
    _validate_same_identity(previous, current)
    return _compare_mods(previous, current, mod_group="implicit")

def _strip_line_tags(line: str) -> str:
    return re.sub(r"\{[^}]+\}", "", line)

def classify_base_implicit_ids(
    item: UniqueItem,
    *,
    ids_by_base: Mapping[str, tuple[str, ...]],
) -> ImplicitVerdict:
    base_ids = ids_by_base.get(item.base_type)

    if base_ids is None:
        return ImplicitVerdict.UNKNOWN

    observed = Counter(
        mod.mod_id for mod in item.mods if mod.mod_group == "implicit"
    )

    base = Counter(base_ids)

    if observed == base:
        return ImplicitVerdict.MATCH

    if (
        item.base_type.endswith(" Belt")
        and base_ids
        and not any(mid.startswith("BeltImplicitCharmSlots") for mid in base_ids)
        and observed == base + Counter({"BeltImplicitCharmSlots2": 1})
    ):
        return ImplicitVerdict.CHARM_SLOT_REVIEW

    return ImplicitVerdict.MISMATCH

def classify_base_implicit_text(
    item: UniqueItem,
    *,
    base_lines: tuple[str, ...] | None,
    mod_texts: Mapping[str, tuple[str, ...]],
) -> ImplicitVerdict:
    if not base_lines:
        return ImplicitVerdict.UNKNOWN

    base = Counter(
        _strip_line_tags(line) for line in base_lines
    )

    observed: Counter[str] = Counter()

    for mod in item.mods:
        if mod.mod_group != "implicit":
            continue

        lines = mod_texts.get(mod.mod_id)

        if not lines:
            return ImplicitVerdict.UNKNOWN

        observed.update(
            _strip_line_tags(line) for line in lines
        )

    if not observed or "" in base or "" in observed:
        return ImplicitVerdict.UNKNOWN

    if observed == base:
        return ImplicitVerdict.MATCH

    return ImplicitVerdict.MISMATCH

def _compare_mods(
    previous: UniqueItem,
    current: UniqueItem,
    *,
    mod_group: str,
) -> ModDiff:
    """Compare one modifier group after the caller validates the pair."""

    previous_stats = _stats_by_id(previous, mod_group)
    current_stats = _stats_by_id(current, mod_group)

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

    return ModDiff(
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

def find_base_migration(
        block: UniqueBlock,
        previous: UniqueIndex,
        current: UniqueIndex,
) -> tuple[UniqueItem, UniqueItem] | None:
    """Find a possible base change for review"""
    known_bases = {
        base
        for index in (previous, current)
        for name, base in index
        if name == block.name
    }

    lua_bases = find_current_base_types(block, known_bases)
    if len(lua_bases) != 1:
        return None

    runemastered = lua_bases[0].startswith("Runemastered ")

    def candidates(index: UniqueIndex) -> list[UniqueItem]:
        return [
            item
            for base in known_bases
            if base.startswith("Runemastered ") == runemastered
            for item in index.get((block.name, base), ())
        ]

    old_items = candidates(previous)
    new_items = candidates(current)
    if len(old_items) != 1 or len(new_items) != 1:
        return None

    old = old_items[0]
    new = new_items[0]
    if old.base_type == new.base_type:
        return None

    return old, new

def compare_base_migration(
        block: UniqueBlock,
        previous: UniqueIndex,
        current: UniqueIndex,
) -> BaseMigrationReview | None:
    pair = find_base_migration(block, previous, current)
    if pair is None:
        return None

    old, new = pair
    return BaseMigrationReview(
        block=block,
        previous=old,
        current=new,
        explicit_diff=_compare_mods(old, new, mod_group="explicit"),
        implicit_diff=_compare_mods(old, new, mod_group="implicit"),
    )

def analyze_patch_blocks(
    blocks: tuple[UniqueBlock, ...],
    *,
    previous: UniqueDataset,
    current: UniqueDataset,
    ids_by_base: Mapping[str, tuple[str, ...]] | None = None,
) -> PatchAnalysis:
    ids_by_base = ids_by_base or {}
    previous_index = index_uniques_by_identity(previous)
    current_index = index_uniques_by_identity(current)
    previous_names = {name for name, _ in previous_index}
    current_names = {name for name, _ in current_index}

    exact_matches: list[ItemComparison] = []
    skipped: list[SkippedPatchBlock] = []

    migration_reviews: list[BaseMigrationReview] = []

    for block in blocks:
        current_candidates = find_unique_candidates(block, current_index)

        if len(current_candidates) > 1:
            reason = PatchSkipReason.AMBIGUOUS_CURRENT
        elif not current_candidates:
            if block.name in current_names:
                reason = PatchSkipReason.CURRENT_BASE_MISMATCH
            else:
                reason = PatchSkipReason.MISSING_CURRENT_NAME
        else:
            current_item = current_candidates[0]
            identity = _item_identity(current_item)
            previous_candidates = previous_index.get(identity, ())

            if len(previous_candidates) == 1:
                old = previous_candidates[0]
                exact_matches.append(
                    ItemComparison(
                        block=block,
                        previous=old,
                        current=current_item,
                        implicit_id_verdict=classify_base_implicit_ids(
                            current_item, ids_by_base=ids_by_base,
                        ),
                        base_implicit_ids=ids_by_base.get(
                            current_item.base_type
                        ),
                        explicit_diff=compare_explicit_mod_ids(
                            old, current_item
                        ),
                        implicit_diff=compare_implicit_mod_ids(
                            old, current_item
                        ),
                    )
                )
                continue

            if previous_candidates:
                reason = PatchSkipReason.AMBIGUOUS_PREVIOUS
            elif current_item.name in previous_names:
                reason = PatchSkipReason.PREVIOUS_BASE_MISMATCH
            else:
                reason = PatchSkipReason.MISSING_PREVIOUS_NAME

        if reason in (
            PatchSkipReason.CURRENT_BASE_MISMATCH,
            PatchSkipReason.PREVIOUS_BASE_MISMATCH,
        ):
            review = compare_base_migration(block, previous_index, current_index)
            if review is not None:
                verdict = classify_base_implicit_ids(
                    review.current, ids_by_base=ids_by_base,
                )
                migration_reviews.append(
                    replace(
                        review,
                        implicit_id_verdict=verdict,
                        base_implicit_ids=ids_by_base.get(
                            review.current.base_type
                        ),
                    )
                )
                continue

        skipped.append(SkippedPatchBlock(block, reason))

    return PatchAnalysis(
        exact_matches=tuple(exact_matches),
        skipped=tuple(skipped),
        migration_reviews=tuple(migration_reviews),
    )


def compare_patch_blocks(
    blocks: tuple[UniqueBlock, ...],
    *,
    previous: UniqueDataset,
    current: UniqueDataset,
) -> tuple[tuple[UniqueItem, ModDiff], ...]:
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
    same_group_ids = tuple(
        mod.mod_id
        for mod in unique.mods
        if mod.mod_group == occurrence.mod_group
    )

    if occurrence.mod_id in same_group_ids:
        return (occurrence.mod_id,)

    existing_text = mod_texts.get(occurrence.mod_id)

    if not existing_text or not all(
        line.strip() for line in existing_text
    ):
        return ()

    return tuple(
        mod_id
        for mod_id in same_group_ids
        if mod_texts.get(mod_id) == existing_text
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

def review_patch_match(
        match: ModMatch,
        comparison: ItemComparison,
) -> ModMatch:
    if match.status is not ModMatchStatus.REPLACEMENT:
        return match

    review = replace(
        match,
        status=ModMatchStatus.REQUIRES_VERSION_REVIEW,
    )

    if _item_identity(comparison.previous) != _item_identity(comparison.current):
        return review

    if len(match.candidate_ids) != 1:
        return review

    group = match.occurrence.mod_group

    if group == "explicit":
        diff = comparison.explicit_diff
    elif group == "implicit":
        diff = comparison.implicit_diff
    else:
        return review

    source_id = match.occurrence.mod_id

    if any(mod.mod_id == source_id for mod in comparison.previous.mods):
        return review

    target_id, = match.candidate_ids

    if (
        target_id not in diff.retained_ids
        or target_id in diff.range_changed_ids
        or target_id in diff.stat_changed_ids
    ):
        return review

    return match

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

def _resolve_mod_group(
        occurrence: ModOccurrence,
        unique: UniqueItem,
        mod_texts: Mapping[ str, tuple[str, ...]],
        base_implicit_lines: tuple[str, ...],
        desecrated_ids: frozenset[str],
        granted_skill_ids: frozenset[str],
) -> ModOccurrence | None:
    groups = {
        mod.mod_group
        for mod in unique.mods
        if mod.mod_id == occurrence.mod_id
    }

    if occurrence.mod_id in desecrated_ids:
        if occurrence.mod_group == "explicit" and groups == {"desecrated"}:
            return replace(occurrence, mod_group="desecrated")
        return None

    if occurrence.mod_id in granted_skill_ids:
        if not groups:
            return None

        if occurrence.mod_group == "explicit" and groups == {"desecrated"}:
            return replace(occurrence, mod_group="desecrated")

    tagged = occurrence.variant_numbers or occurrence.version_numbers

    if occurrence.mod_group == "explicit" and tagged and base_implicit_lines:
        base_text = {
            _strip_line_tags(line)
            for line in base_implicit_lines
        }

        lines = mod_texts.get(occurrence.mod_id, ())

        if any(_strip_line_tags(line) in base_text for line in lines):
            if groups == {"implicit"}:
                return replace(
                    occurrence,
                    mod_group="implicit",
                )

            return None

    if groups and groups != {occurrence.mod_group}:
        return None

    return occurrence

def match_block_mods(
        block: UniqueBlock,
        unique: UniqueItem,
        mod_texts: Mapping[str, tuple[str, ...]],
        *,
        base_implicit_lines: tuple[str, ...] = (),
        desecrated_ids: frozenset[str] = frozenset(),
        granted_skill_ids: frozenset[str] = frozenset(),
        binary_mod_ids: frozenset[str] = frozenset(),
) -> tuple[ModMatch, ...]:
    item_mod_ids = {mod.mod_id for mod in unique.mods}
    
    occurrences = find_mod_occurrences(
        block,
        known_mod_ids=(
            mod_texts.keys() | item_mod_ids | granted_skill_ids | binary_mod_ids
        ),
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

    if "Base Implicits: false" in block.lines:
        base_implicit_lines = ()

    for occurrence in current_occurrences:
        resolved = _resolve_mod_group(
            occurrence,
            unique,
            mod_texts,
            base_implicit_lines,
            desecrated_ids=desecrated_ids,
            granted_skill_ids=granted_skill_ids,
        )

        if resolved is None:
            matches.append(classify_mod_match(occurrence, ()))
            continue

        candidate_ids = find_mod_id_candidates(
            resolved,
            unique,
            mod_texts,
        )

        if (
            resolved.mod_group != "desecrated"
            and not desecrated_ids.isdisjoint(candidate_ids)
        ):
            candidate_ids = ()

        if (
            resolved.mod_id not in granted_skill_ids
            and not granted_skill_ids.isdisjoint(candidate_ids)
        ):
            candidate_ids = ()

        match = classify_mod_match(
            resolved,
            candidate_ids,
            shared_with_legacy=_is_shared_with_legacy(
                block,
                resolved,
            ),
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
        *,
        base_implicits: Mapping[str, tuple[str, ...]] | None = None,
        desecrated_ids: frozenset[str] = frozenset(),
        granted_skill_ids: frozenset[str] = frozenset(),
        binary_mod_ids: frozenset[str] = frozenset(),
) -> BlockAnalysis:
    unique_candidates = find_unique_candidates(
        block,
        unique_index,
    )

    if len(unique_candidates) == 1:
        unique = unique_candidates[0]

        base_lines = (
            base_implicits.get(unique.base_type, ())
            if base_implicits is not None
            else ()
        )

        mod_matches = match_block_mods(
            block,
            unique,
            mod_texts,
            base_implicit_lines=base_lines,
            desecrated_ids=desecrated_ids,
            granted_skill_ids=granted_skill_ids,
            binary_mod_ids=binary_mod_ids,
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
        *,
        base_implicits: Mapping[str, tuple[str, ...]] | None = None,
        desecrated_ids: frozenset[str] = frozenset(),
        granted_skill_ids: frozenset[str] = frozenset(),
        binary_mod_ids: frozenset[str] = frozenset(),
) -> tuple[BlockAnalysis, ...]:
    return tuple(
        analyze_unique_block(
            block,
            unique_index,
            mod_texts,
            base_implicits=base_implicits,
            desecrated_ids=desecrated_ids,
            granted_skill_ids=granted_skill_ids,
            binary_mod_ids=binary_mod_ids,
        )
        for block in blocks
    )