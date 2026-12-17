import re
from collections.abc import Mapping
from dataclasses import replace

from .models import (
    ItemComparison,
    ImplicitResolution,
    PatchAnalysis,
    ModStat,
    ModStatChange,
    RangeVerdict,
    UniqueBlock,
    UniqueItem,
)
from .patcher import MOD_ID_PATTERN
from .unique_lua_loader import parse_mod_line


def resolve_implicit_ids(
    comparison: ItemComparison,
    resolution: ImplicitResolution,
) -> tuple[str, ...] | None:
    if resolution in (
        ImplicitResolution.UNRESOLVED,
        ImplicitResolution.KEEP_LUA,
    ):
        return None

    if resolution is ImplicitResolution.USE_JSON:
        return tuple(
            mod.mod_id
            for mod in comparison.current.mods
            if mod.mod_group == "implicit"
        )

    if resolution is ImplicitResolution.USE_BINARY:
        if comparison.base_implicit_ids is None:
            raise ValueError("Binary implicit data unavailable")

        return comparison.base_implicit_ids

    raise ValueError(f"Unsupported resolution: {resolution}")

def preview_implicit_version(
    comparison: ItemComparison,
    resolution: ImplicitResolution,
    patch: str,
) -> tuple[str, ...] | None:
    target = resolve_implicit_ids(comparison, resolution)
    block = comparison.block
    lines = block.lines

    if (
        target is None
        or len(target) != 1
        or block.versions
        or block.variants
        or comparison.previous.base_type != comparison.current.base_type
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[a-z]?", patch)
    ):
        return None

    implicit_headers = [
        line for line in lines
        if line.startswith("Implicits:")
    ]

    base_headers = [
        line for line in lines
        if line.startswith("Base Implicits:")
    ]

    if (
        implicit_headers != ["Implicits: 1"]
        or base_headers != ["Base Implicits: false"]
    ):
        return None

    index = lines.index("Implicits: 1")
    if lines.index("Base Implicits: false") >= index:
        return None

    if index + 1 >= len(lines):
        return None

    old_id = lines[index + 1]
    new_id = target[0]
    previous_ids = {
        mod.mod_id
        for mod in comparison.previous.mods
        if mod.mod_group == "implicit"
    }

    if old_id not in previous_ids:
        return None

    if (
        old_id == new_id
        or not MOD_ID_PATTERN.fullmatch(old_id)
        or not MOD_ID_PATTERN.fullmatch(new_id)
        or comparison.base_implicit_ids != target
    ):
        return None

    header = [
        line for line in lines[:index]
        if line != "Base Implicits: false"
    ]

    return (
        *header,
        f"Version: Pre {patch}",
        "Version: Current",
        "Implicits: 2",
        f"{{version:1}}{old_id}",
        f"{{version:2}}{new_id}",
        *lines[index + 2:],
    )

def classify_range_change(
        observed: ModStatChange,
        binary: ModStatChange | None,
) -> RangeVerdict:
    if binary is None or observed.mod_id != binary.mod_id:
        return RangeVerdict.REVIEW

    groups = (
        observed.previous_stats,
        observed.current_stats,
        binary.previous_stats,
        binary.current_stats,
    )

    indexed: list[dict[str, ModStat]] = []

    for group in groups:
        by_id = {stat.stat_id: stat for stat in group}

        if not by_id or len(by_id) != len(group):
            return RangeVerdict.REVIEW

        indexed.append(by_id)

    old, new, before, after = indexed

    if not (old.keys() == new.keys() == before.keys() == after.keys()):
        return RangeVerdict.REVIEW

    for samples, limits in ((old, before), (new, after)):
        for stat_id, sample in samples.items():
            bound = limits[stat_id]

            if not (
                bound.minimum <= sample.minimum
                <= sample.maximum <= bound.maximum
            ):
                return RangeVerdict.REVIEW

    if before == after:
        return RangeVerdict.UNCHANGED

    if old == before and new == after:
        return RangeVerdict.CONFIRMED

    return RangeVerdict.REVIEW

def _legacy_ranges(
    comparison: ItemComparison,
    mods: tuple[str, ...],
    previous_catalog: Mapping[str, tuple[ModStat, ...]],
    current_catalog: Mapping[str, tuple[ModStat, ...]],
) -> dict[str, str] | None:
    diff = comparison.explicit_diff

    if (
        not diff.range_changed_ids.issubset(diff.retained_ids)
        or len(diff.change_details) != len(diff.range_changed_ids)
        or {change.mod_id for change in diff.change_details} != diff.range_changed_ids
    ):
        return None

    legacy: dict[str, str] = {}

    for change in diff.change_details:
        mod_id = change.mod_id

        if mods.count(mod_id) != 1:
            return None

        previous_stats = previous_catalog.get(mod_id)
        current_stats = current_catalog.get(mod_id)

        if previous_stats is None or current_stats is None:
            return None

        binary = ModStatChange(
            mod_id,
            previous_stats,
            current_stats,
        )

        verdict = classify_range_change(change, binary)

        if verdict is RangeVerdict.UNCHANGED:
            continue

        if verdict is not RangeVerdict.CONFIRMED:
            return None

        previous_by_id = {
            stat.stat_id: stat
            for stat in previous_stats
        }

        ranges: list[str] = []

        for current in current_stats:
            old = previous_by_id[current.stat_id]

            if not all(float(n).is_integer() for n in (old.minimum, old.maximum)):
                return None

            ranges.append(
                f"[{int(old.minimum)},{int(old.maximum)}]"
            )

        legacy[mod_id] = "".join(ranges)

    return legacy

def _render_versions(
        comparison: ItemComparison,
        start: int,
        patch: str,
        legacy: Mapping[str, str],
) -> tuple[str, ...] | None:
    block = comparison.block
    lines = block.lines
    diff = comparison.explicit_diff

    current = len(block.versions) or 1
    first = start + len(block.versions)

    preview = [
        *lines[:start],
        *(f"Version: {label}" for label in block.versions[:-1]),
        f"Version: Pre {patch}",
        "Version: Current",
    ]

    for offset, line in enumerate(lines[first:], start=first):
        mod = parse_mod_line(line, block.start_line + offset)

        if mod is None:
            return None

        mod_id = mod.mod_id
        numbers = mod.version_numbers

        if numbers and current not in numbers:
            if mod_id in legacy and line.endswith(mod_id):
                return None

            preview.append(line)

        elif mod_id in diff.removed_ids:
            if numbers:
                preview.append(line)

            else:
                indices = ",".join(
                    map(str, range(1, current + 1))
                )

                preview.append(
                    f"{{version:{indices}}}{mod_id}"
                )

        elif mod_id in legacy:
            old_versions = numbers or tuple(range(1, current + 1))
            indices = ",".join(map(str, old_versions))

            preview.append(
                f"{{version:{indices}}}{mod_id}{legacy[mod_id]}"
            )

            preview.append(
                f"{{version:{current +1}}}{mod_id}"
            )

        elif numbers:
            indices = ",".join(map(str, (*numbers, current +1)))

            preview.append(
                f"{{version:{indices}}}{mod_id}"
            )

        else:
            preview.append(line)

    for mod_id in sorted(diff.added_ids):
        preview.append(
            f"{{version:{current + 1}}}{mod_id}"
        )

    return tuple(preview)

def preview_range_version(
    comparison: ItemComparison,
    *,
    patch: str,
    previous_catalog: Mapping[str, tuple[ModStat, ...]],
    current_catalog: Mapping[str, tuple[ModStat, ...]],
) -> tuple[str, ...] | None:
    if comparison.block.variants:
        normalized = normalize_historical_variants(comparison.block)

        if normalized is None:
            return None

        comparison = replace(comparison, block=normalized)

    block = comparison.block
    lines = block.lines
    diff = comparison.explicit_diff

    if (
        not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[a-z]?", patch)
        or comparison.previous.base_type != comparison.current.base_type
        or lines[:2] != (comparison.current.name, comparison.current.base_type)
        or block.variants
        or comparison.implicit_diff.has_changes
        or diff.added_ids
        or diff.removed_ids
        or diff.stat_changed_ids
        or not diff.range_changed_ids
    ):
        return None

    start = 2

    while start < len(lines) and lines[start].startswith(("League: ", "Source: ")):
        start += 1

    mods = _current_explicit_ids(comparison, start, patch)

    if mods is None or not all(MOD_ID_PATTERN.fullmatch(m) for m in mods):
        return None

    if block.versions and (
        len(mods) != len(set(mods)) or set(mods) != diff.retained_ids
    ):
        return None

    legacy = _legacy_ranges(
        comparison,
        mods,
        previous_catalog,
        current_catalog,
    )

    if not legacy:
        return None

    return _render_versions(
        comparison,
        start,
        patch,
        legacy,
    )

def _explicit_stats_match(
    item: UniqueItem,
    mod_id: str,
    limits: tuple[ModStat, ...] | None,
) -> bool:
    matches = [
        mod for mod in item.mods
        if mod.mod_group == "explicit" and mod.mod_id == mod_id
    ]

    if len(matches) != 1 or not limits:
        return False

    stats = matches[0].stats
    observed = {s.stat_id: s for s in stats}
    bounds = {s.stat_id: s for s in limits}

    if (
        len(observed) != len(stats)
        or len(bounds) != len(limits)
        or observed.keys() != bounds.keys()
    ):
        return False

    for stat_id, sample in observed.items():
        bound = bounds[stat_id]

        if not (
            bound.minimum <= sample.minimum
            <= sample.maximum <= bound.maximum
        ):
            return False

    return True

def normalize_historical_variants(
        block: UniqueBlock,
) -> UniqueBlock | None:
    labels = block.variants
    lines = block.lines

    if block.versions or len(labels) < 2 or labels[-1] != "Current":
        return None

    if len(lines) < 3 or lines[1].startswith("{"):
        return None

    previous = (-1, -1, -1, "")

    for label in labels[:-1]:
        match = re.fullmatch(
            r"Pre ([0-9]+)\.([0-9]+)\.([0-9]+)([a-z]?)",
            label,
        )

        if not match:
            return None

        key = (
            int(match[1]),
            int(match[2]),
            int(match[3]),
            match[4],
        )

        if key <= previous:
            return None

        previous = key

    start = 2

    while start < len(lines) and lines[start].startswith(("League: ", "Source: ")):
        start += 1

    end = start + len(labels)

    headers = tuple(
        f"Variant: {label}" for label in labels
    )

    if lines[start:end] != headers:
        return None

    output = list(lines[:start])

    output.extend(
        f"Version: {label}" for label in labels
    )

    tagged = False

    for offset, line in enumerate(lines[end:], start=end):
        if MOD_ID_PATTERN.fullmatch(line):
            output.append(line)
            continue

        mod = parse_mod_line(line, block.start_line + offset)

        if mod is None or not mod.variant_numbers:
            return None

        numbers = mod.variant_numbers
        tag = "{variant:" + ",".join(map(str, numbers)) + "}"

        if (
            not line.startswith(tag + mod.mod_id)
            or len(set(numbers)) != len(numbers)
            or any(n < 1 or n > len(labels) for n in numbers)
        ):
            return None

        output.append(
            line.replace("{variant:", "{version:", 1)
        )

        tagged = True

    if not tagged:
        return None

    return replace(
        block,
        lines=tuple(output),
        variants=(),
        versions=labels,
    )

def _current_explicit_ids(
    comparison: ItemComparison,
    start: int,
    patch: str,
) -> tuple[str, ...] | None:
    block = comparison.block
    lines = block.lines
    versions = block.versions
    diff = comparison.explicit_diff

    if not versions:
        return lines[start:]

    if len(versions) < 2 or versions[-1] != "Current":
        return None

    if diff.removed_ids and not diff.added_ids:
        return None

    if not diff.added_ids and not diff.range_changed_ids:
        return None

    current = len(versions)

    headers = tuple(
        f"Version: {label}" for label in versions
    )

    if lines[start:start + current] != headers:
        return None

    previous = (-1, -1, -1, "")

    for label in (*versions[:-1], f"Pre {patch}"):
        match = re.fullmatch(
            r"Pre ([0-9]+)\.([0-9]+)\.([0-9]+)([a-z]?)",
            label,
        )

        if not match:
            return None

        key = (
            int(match[1]),
            int(match[2]),
            int(match[3]),
            match[4],
        )

        if key <= previous:
            return None

        previous = key

    ids: list[str] = []
    first = start + current

    shared_removals = diff.removed_ids.intersection(lines[first:])

    if shared_removals and not diff.retained_ids:
        return None

    allowed = diff.retained_ids | shared_removals

    for offset, line in enumerate(lines[first:], start=first):
        mod = parse_mod_line(line, block.start_line + offset)

        if mod is None or mod.mod_id in diff.added_ids:
            return None

        numbers = mod.version_numbers

        if not numbers:
            if line != mod.mod_id or mod.mod_id not in allowed:
                return None

        else:
            if mod.mod_id in shared_removals:
                return None

            tag = "{version:" + ",".join(map(str, numbers)) + "}"

            if (
                not line.startswith(tag + mod.mod_id)
                or len(set(numbers)) != len(numbers)
                or any(n < 1 or n > current for n in numbers)
            ):
                return None

            if current not in numbers:
                continue

            if (
                mod.mod_id not in (diff.removed_ids | diff.retained_ids)
                or line != tag + mod.mod_id
            ):
                return None

        ids.append(mod.mod_id)

    return tuple(ids)

def preview_explicit_id_version(
        comparison: ItemComparison,
        *,
        patch: str,
        previous_catalog: Mapping[str, tuple[ModStat, ...]],
        current_catalog: Mapping[str, tuple[ModStat, ...]],
        confirmed_removals: frozenset[str] = frozenset(),
) -> tuple[str, ...] | None:
    if comparison.block.variants:
        normalized = normalize_historical_variants(comparison.block)

        if normalized is None:
            return None

        comparison = replace(
            comparison,
            block=normalized,
        )

    block = comparison.block
    lines = block.lines
    diff = comparison.explicit_diff

    if (
        not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[a-z]?", patch)
        or comparison.previous.base_type != comparison.current.base_type
        or lines[:2] != (comparison.current.name, comparison.current.base_type)
        or block.variants
        or comparison.implicit_diff.has_changes
        or diff.stat_changed_ids
    ):
        return None

    if not diff.added_ids:
        if (
            not diff.removed_ids
            or not diff.retained_ids
            or confirmed_removals != diff.removed_ids
        ):
            return None

    start = 2

    while start < len(lines) and lines[start].startswith(("League: ", "Source: ")):
        start += 1

    mods = _current_explicit_ids(comparison, start, patch)

    if mods is None:
        return None

    existing = set(mods)
    added = sorted(diff.added_ids)

    if (
        len(existing) != len(mods)
        or existing != (diff.retained_ids | diff.removed_ids)
        or existing & diff.added_ids
        or not all(MOD_ID_PATTERN.fullmatch(m) for m in (*mods, *added))
    ):
        return None

    for mod_id in diff.removed_ids:
        old_stats = previous_catalog.get(mod_id)

        if old_stats != current_catalog.get(mod_id):
            return None

        if not _explicit_stats_match(comparison.previous, mod_id, old_stats):
            return None

    for mod_id in added:
        if mod_id in previous_catalog:
            return None

        new_stats = current_catalog.get(mod_id)

        if not _explicit_stats_match(comparison.current, mod_id, new_stats):
            return None

    legacy = _legacy_ranges(
        comparison,
        mods,
        previous_catalog,
        current_catalog,
    )

    if legacy is None:
        return None

    return _render_versions(
        comparison,
        start,
        patch,
        legacy,
    )

def plan_versions(
    analysis: PatchAnalysis,
    *,
    patch: str,
    previous_catalog: Mapping[str, tuple[ModStat, ...]],
    current_catalog: Mapping[str, tuple[ModStat, ...]],
) -> PatchAnalysis:
    if not previous_catalog or not current_catalog:
        raise ValueError("Both modifier catalogs are required")

    planned: list[ItemComparison] = []

    for pair in analysis.exact_matches:
        diff = pair.explicit_diff
        preview = None

        if diff.added_ids or diff.range_changed_ids:
            planner = (
                preview_explicit_id_version
                if diff.added_ids
                else preview_range_version
            )

            preview = planner(
                pair,
                patch=patch,
                previous_catalog=previous_catalog,
                current_catalog=current_catalog,
            )

        planned.append(replace(pair, version_preview=preview))

    return replace(analysis, exact_matches=tuple(planned))