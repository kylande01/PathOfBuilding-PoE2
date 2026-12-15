from .models import (
    BlockAnalysis,
    ExplicitModDiff,
    ModMatchStatus,
    ModStat,
    PatchSkipReason,
    SkippedPatchBlock,
    UniqueItem,
)


def format_analysis_summary(
        analyses: tuple[BlockAnalysis, ...],
) -> str:
    exact_identity_count = sum(
        1
        for analysis in analyses
        if len(analysis.unique_candidates) ==1
    )
    unmatched_identity_count = sum(
        1
        for analysis in analyses
        if not analysis.unique_candidates
    )
    ambiguous_identity_count = sum(
        1
        for analysis in analyses
        if len(analysis.unique_candidates) > 1
    )

    mod_matches = [
        match
        for analysis in analyses
        for match in analysis.mod_matches
    ]

    already_current_count = sum(
        1
        for match in mod_matches
        if match.status is ModMatchStatus.ALREADY_CURRENT
    )
    replacement_count = sum(
        1
        for match in mod_matches
        if match.status is ModMatchStatus.REPLACEMENT
    )
    unresolved_count = sum(
        1
        for match in mod_matches
        if match.status is ModMatchStatus.UNRESOLVED
    )
    ambiguous_mod_count = sum(
        1
        for match in mod_matches
        if match.status is ModMatchStatus.AMBIGUOUS
    )
    review_count = sum(
        1
        for match in mod_matches
        if match.status is ModMatchStatus.REQUIRES_VERSION_REVIEW
    )
    in_use_count = sum(
        1
        for match in mod_matches
        if match.status is ModMatchStatus.TARGET_IN_USE
    )

    lines = [
        f"Blocks analyzed: {len(analyses)}",
        f"Exact unique identities: {exact_identity_count}",
        f"Unmatched unique identities: {unmatched_identity_count}",
        f"Ambiguous unique identities: {ambiguous_identity_count}",
        f"Already-current mods: {already_current_count}",
        f"Replacement candidates: {replacement_count}",
        f"Unresolved mods: {unresolved_count}",
        f"Ambiguous mods: {ambiguous_mod_count}",
        f"Version review: {review_count}",
        f"Target in use: {in_use_count}",
    ]
    return "\n".join(lines)

def format_analysis_report(
            analyses: tuple[BlockAnalysis, ...],
) -> str:
    lines = [format_analysis_summary(analyses)]

    for analysis in analyses:
        for match in analysis.mod_matches:
            if (
                match.status is ModMatchStatus.REPLACEMENT
                and len(match.candidate_ids) == 1
            ):
                lines.append(
                    "Replacement line "
                    f"{match.occurrence.line_number}: "
                    f"{match.occurrence.mod_id} "
                    f"-> {match.candidate_ids[0]}"
                )
            elif (
                match.status is ModMatchStatus.REQUIRES_VERSION_REVIEW
                and len(match.candidate_ids) == 1
            ):
                lines.append(
                    f"Version review line {match.occurrence.line_number}: "
                    f"{match.occurrence.mod_id} -> {match.candidate_ids[0]}"
                )
            elif (
                match.status is ModMatchStatus.TARGET_IN_USE
                and len(match.candidate_ids) == 1
            ):
                lines.append(
                    f"Target in use line {match.occurrence.line_number}: "
                    f"{match.occurrence.mod_id} -> {match.candidate_ids[0]}"
                )
            elif match.status is ModMatchStatus.UNRESOLVED:
                lines.append(
                    "Unresolved line "
                    f"{match.occurrence.line_number}: "
                    f"{match.occurrence.mod_id}"
                )
            elif match.status is ModMatchStatus.AMBIGUOUS:
                candidate_text = ", ".join(match.candidate_ids)
                lines.append(
                    "Ambiguous line "
                    f"{match.occurrence.line_number}: "
                    f"{match.occurrence.mod_id} "
                    f"-> {candidate_text}"
                )

    return "\n".join(lines)

def _format_number(value: float) -> str:
    return str(value).removesuffix(".0")

def _format_stats(stats: tuple[ModStat, ...]) -> str:
    if not stats:
        return "(no stats recorded)"

    return " | ".join(
        f"{stat.stat_id} "
        f"[{_format_number(stat.minimum)}, {_format_number(stat.maximum)}]"
        for stat in stats
    )

def format_item_diff(item: UniqueItem, diff: ExplicitModDiff) -> str:
    lines = [f"{item.name} ({item.base_type})"]

    lines.extend(
        f"Removed: {mod_id}"
        for mod_id in sorted(diff.removed_ids)
    )

    lines.extend(
        f"Added: {mod_id}"
        for mod_id in sorted(diff.added_ids)
    )

    for change in diff.change_details:
        if change.mod_id in diff.stat_changed_ids:
            label = "Stat ID change"
        elif change.mod_id in diff.range_changed_ids:
            label = "Range change"
        else:
            raise ValueError(f"Unclassified change for {change.mod_id}")

        lines.append(f"{label}: {change.mod_id}")
        lines.append(f"  Before: {_format_stats(change.previous_stats)}")
        lines.append(f"  After: {_format_stats(change.current_stats)}")

    return "\n".join(lines)

def format_patch_details(
        comparisons: tuple[tuple[UniqueItem, ExplicitModDiff], ...],
) -> str:
    changed = [
        (item, diff)
        for item, diff in comparisons
        if diff.has_changes
    ]

    changed.sort(
        key=lambda pair: (
            pair[0].name.casefold(),
            pair[0].base_type.casefold(),
        )
    )

    return "\n\n".join(
        format_item_diff(item, diff)
        for item, diff in changed
    )

def format_patch_summary(
    comparisons: tuple[tuple[UniqueItem, ExplicitModDiff], ...],
    *,
    previous_league: str,
    current_league: str,
) -> str:
    compared = len(comparisons)
    changed = sum(diff.has_changes for _, diff in comparisons)
    unchanged = compared - changed

    removed = sum(len(diff.removed_ids) for _, diff in comparisons)
    added = sum(len(diff.added_ids) for _, diff in comparisons)
    ranges = sum(len(diff.range_changed_ids) for _, diff in comparisons)
    stats = sum(len(diff.stat_changed_ids) for _, diff in comparisons)

    total_changes = removed + added + ranges + stats

    lines = [
        "Unique Item Patch Comparison",
        f"{previous_league} -> {current_league}",
        "",
        f"Items compared: {compared}",
        f"Items changed: {changed}",
        f"Items unchanged: {unchanged}",
        "",
        f"Modifiers removed: {removed}",
        f"Modifiers added: {added}",
        f"Modifier ranges changed: {ranges}",
        f"Modifier stat IDs changed: {stats}",
        "",
        f"Total modifier changes: {total_changes}",
    ]

    return "\n".join(lines)

SKIP_REASON_LABELS = {
    PatchSkipReason.MISSING_CURRENT_NAME: "Missing current name",
    PatchSkipReason.CURRENT_BASE_MISMATCH: "Current base mismatch",
    PatchSkipReason.AMBIGUOUS_CURRENT: "Ambiguous current identity",
    PatchSkipReason.MISSING_PREVIOUS_NAME: "Missing previous name",
    PatchSkipReason.PREVIOUS_BASE_MISMATCH: "Previous base mismatch",
    PatchSkipReason.AMBIGUOUS_PREVIOUS: "Ambiguous previous identity",
}

def format_skipped_blocks(skipped: tuple[SkippedPatchBlock, ...]) -> str:
    if not skipped:
        return ""

    groups: dict[PatchSkipReason, list[str]] = {
        reason: [] for reason in PatchSkipReason
    }

    for entry in skipped:
        block = entry.block
        location = f"line {block.start_line}"

        if block.source_path is not None:
            location = f"{block.source_path.name}, {location}"

        groups[entry.reason].append(f"  {block.name} ({location})")

    lines = [f"Skipped items: {len(skipped)}"]
    for reason, entries in groups.items():
        lines.append(f"{SKIP_REASON_LABELS[reason]}: {len(entries)}")
        lines.extend(entries)

    return "\n".join(lines)

def format_patch_report(
    comparisons: tuple[tuple[UniqueItem, ExplicitModDiff], ...],
    *,
    previous_league: str,
    current_league: str,
    skipped: tuple[SkippedPatchBlock, ...] = (),
) -> str:
    summary = format_patch_summary(
        comparisons,
        previous_league=previous_league,
        current_league=current_league,
    )
    sections = (
        summary,
        format_skipped_blocks(skipped),
        format_patch_details(comparisons),
    )
    return "\n\n".join(section for section in sections if section)