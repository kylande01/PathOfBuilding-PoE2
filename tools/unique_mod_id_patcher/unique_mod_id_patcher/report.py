from .models import (
    BaseMigrationReview,
    BlockAnalysis,
    ItemComparison,
    ModDiff,
    ModMatchStatus,
    ModStat,
    PatchSkipReason,
    SkippedPatchBlock,
    UniqueBlock,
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
            *,
            show_sources: bool = False,
) -> str:
    lines = [format_analysis_summary(analyses)]

    for analysis in analyses:
        if show_sources and any(
            match.status is not ModMatchStatus.ALREADY_CURRENT
            for match in analysis.mod_matches
        ):
            lines.append("")
            lines.append(_format_block_heading(analysis.block))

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

def format_item_diff(item: UniqueItem, diff: ModDiff) -> str:
    lines = [f"{item.name} ({item.base_type})"]
    lines.extend(_format_modifier_lines(diff))
    return "\n".join(lines)

def _format_modifier_lines(diff: ModDiff) -> list[str]:
    lines: list[str] = []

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

    return lines

ReportEntry = ItemComparison | tuple[UniqueItem, ModDiff]


def _format_group_lines(entry: ItemComparison) -> list[str]:
    lines: list[str] = []

    for label, diff in (
        ("Explicit", entry.explicit_diff),
        ("Implicit", entry.implicit_diff),
    ):
        if diff.has_changes:
            lines.append(f"{label} modifiers:")
            lines.extend(_format_modifier_lines(diff))

    if (
    entry.implicit_diff.has_changes
    or entry.requires_implicit_review
    or isinstance(entry, BaseMigrationReview)
    ):
        label = entry.implicit_id_verdict.value.replace("_", " ").capitalize()
        lines.append(f"Base implicit IDs: {label}")

    return lines

def format_patch_details(
    comparisons: tuple[ReportEntry, ...],
) -> str:
    changed: list[tuple[str, str, str]] = []

    for entry in comparisons:
        if isinstance(entry, ItemComparison):
            if not (entry.has_changes or entry.requires_implicit_review):
                continue

            item = entry.current
            heading = f"{item.name} ({item.base_type})"
            detail = "\n".join([
                heading,
                *_format_group_lines(entry),
            ])
        else:
            item, diff = entry

            if not diff.has_changes:
                continue

            detail = format_item_diff(item, diff)

        changed.append((
            item.name.casefold(),
            item.base_type.casefold(),
            detail,
        ))

    changed.sort(key=lambda row: row[:2])

    return "\n\n".join(
        detail for _, _, detail in changed
    )

def _change_count(diff: ModDiff) -> int:
    return (
        len(diff.removed_ids)
        + len(diff.added_ids)
        + len(diff.range_changed_ids)
        + len(diff.stat_changed_ids)
    )

def format_patch_summary(
    comparisons: tuple[ReportEntry, ...],
    *,
    previous_league: str,
    current_league: str,
    migration_reviews: tuple[BaseMigrationReview, ...] = (),
) -> str:
    entries = comparisons + migration_reviews

    explicit: list[ModDiff] = []
    implicit: list[ModDiff] = []
    changed = 0
    implicit_reviews = 0

    for entry in entries:
        if isinstance(entry, ItemComparison):
            explicit.append(entry.explicit_diff)
            implicit.append(entry.implicit_diff)
            changed += entry.has_changes
            implicit_reviews += entry.requires_implicit_review
        else:
            _, diff = entry
            explicit.append(diff)
            changed += diff.has_changes

    compared = len(entries)
    unchanged = compared - changed

    diffs = explicit + implicit

    removed = sum(len(diff.removed_ids) for diff in diffs)
    added = sum(len(diff.added_ids) for diff in diffs)
    ranges = sum(len(diff.range_changed_ids) for diff in diffs)
    stats = sum(len(diff.stat_changed_ids) for diff in diffs)

    total_changes = removed + added + ranges + stats

    lines = [
        "Unique Item Patch Comparison",
        f"{previous_league} -> {current_league}",
        "",
        f"Items compared: {compared}",
        f"Items changed: {changed}",
        f"Items unchanged: {unchanged}",
        f"Items requiring implicit review: {implicit_reviews}"
        "",
        f"Modifiers removed: {removed}",
        f"Modifiers added: {added}",
        f"Modifier ranges changed: {ranges}",
        f"Modifier stat IDs changed: {stats}",
        "",
    ]

    if implicit:
        lines.append(
            f"Explicit modifier changes: {sum(map(_change_count, explicit))}"
        )
        lines.append(
            f"Implicit modifier changes: {sum(map(_change_count, implicit))}"
        )

    lines.append(f"Total modifier changes: {total_changes}")

    return "\n".join(lines)

SKIP_REASON_LABELS = {
    PatchSkipReason.MISSING_CURRENT_NAME: "Missing current name",
    PatchSkipReason.CURRENT_BASE_MISMATCH: "Current base mismatch",
    PatchSkipReason.AMBIGUOUS_CURRENT: "Ambiguous current identity",
    PatchSkipReason.MISSING_PREVIOUS_NAME: "Missing previous name",
    PatchSkipReason.PREVIOUS_BASE_MISMATCH: "Previous base mismatch",
    PatchSkipReason.AMBIGUOUS_PREVIOUS: "Ambiguous previous identity",
}

def _format_block_heading(block: UniqueBlock) -> str:
    location = f"line {block.start_line}"
    if block.source_path is not None:
        location = f"{block.source_path.name}, {location}"
    return f"{block.name} ({location})"

def format_skipped_blocks(skipped: tuple[SkippedPatchBlock, ...]) -> str:
    if not skipped:
        return ""

    groups: dict[PatchSkipReason, list[str]] = {
        reason: [] for reason in PatchSkipReason
    }

    for entry in skipped:
        groups[entry.reason].append(f"  {_format_block_heading(entry.block)}")

    lines = [f"Skipped items: {len(skipped)}"]
    for reason, entries in groups.items():
        lines.append(f"{SKIP_REASON_LABELS[reason]}: {len(entries)}")
        lines.extend(entries)

    return "\n".join(lines)

def format_migration_reviews(
        reviews: tuple[BaseMigrationReview, ...],
) -> str:
    if not reviews:
        return ""

    lines = [f"Base migrations requiring review: {len(reviews)}"]

    for review in sorted(reviews, key=lambda r: r.block.name.casefold()):
        lines.append("")
        lines.append(_format_block_heading(review.block))
        lines.append(
            f"Base: {review.previous.base_type} -> {review.current.base_type}"
        )
        group_lines = _format_group_lines(review)

        if not review.explicit_diff.has_changes and not review.implicit_diff.has_changes:
            lines.append("No explicit modifier changes.")

        lines.extend(group_lines)

    return "\n".join(lines)

def format_patch_report(
    comparisons: tuple[ReportEntry, ...],
    *,
    previous_league: str,
    current_league: str,
    skipped: tuple[SkippedPatchBlock, ...] = (),
    migration_reviews: tuple[BaseMigrationReview, ...] = (),
) -> str:
    summary = format_patch_summary(
        comparisons,
        previous_league=previous_league,
        current_league=current_league,
        migration_reviews=migration_reviews,
    )
    sections = (
        summary,
        format_migration_reviews(migration_reviews),
        format_skipped_blocks(skipped),
        format_patch_details(comparisons),
    )
    return "\n\n".join(section for section in sections if section)

def format_version_previews(
    comparisons: tuple[ItemComparison, ...],
) -> str:
    previews: list[str] = []

    for pair in comparisons:
        if pair.version_preview is not None:
            previews.append("\n".join((
                _format_block_heading(pair.block),
                *pair.version_preview,
            )))

    return "\n\n".join([
        f"Version previews: {len(previews)}",
        *previews,
    ])