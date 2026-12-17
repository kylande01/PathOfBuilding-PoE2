import re
from pathlib import Path
from collections.abc import Collection

from .models import ModOccurrence, UniqueBlock

MOD_LINE_PATTERN = re.compile(
    r"^(?P<prefix>(?:\{[^{}\r\n]+\})*)"
    r"(?P<mod_id>[A-Za-z0-9_]+)"
    r"(?P<selectors>(?:\[-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?\])*)$"
)

VARIANT_TAG_PATTERN = re.compile(
    r"\{variant:(?P<numbers>\d+(?:,\d+)*)\}"
)

VERSION_TAG_PATTERN = re.compile(
    r"\{version:(?P<numbers>\d+(?:,\d+)*)\}"
)

DECORATED_TEXT_PATTERN = re.compile(
    r"^(?P<prefix>(?:\{[^{}\r\n]+\})*)(?P<text>.+)$"
)


def _extract_tag_numbers(
        prefix: str,
        pattern: re.Pattern[str],
) -> tuple[int, ...]:
    tag_match = pattern.search(prefix)

    if tag_match is None:
        return ()

    return tuple(
        int(number)
        for number in tag_match.group("numbers").split(",")
    )

def _collect_labels(
        lines: list[str],
        prefix: str,
) -> tuple[str, ...]:
    return tuple(
        line.removeprefix(prefix)
        for line in lines
        if line.startswith(prefix)
    )

def load_unique_blocks(path: Path) -> tuple[UniqueBlock, ...]:
    blocks: list[UniqueBlock] = []
    current_lines: list[str] | None = None
    current_start_line: int | None = None

    with path.open("r", encoding="utf-8") as input_file:
        for line_number, raw_line in enumerate(input_file, start=1):
            line = raw_line.rstrip("\r\n")
            marker = line.strip()

            if marker == "[[":
                if current_lines is not None:
                    raise ValueError(
                        f"Nested unique block on line {line_number}"
                    )

                current_lines = []
                current_start_line = line_number + 1
                continue

            if marker in {"]],[[", "]],", "]]", "]],}"}:
                if current_lines is None or current_start_line is None:
                    raise ValueError(
                        f"Unexpected block ending on line {line_number}"
                    )

                if not current_lines:
                    raise ValueError(
                        f"Empty unique block ending on line {line_number}"
                    )

                blocks.append(
                    UniqueBlock(
                        name=current_lines[0],
                        start_line=current_start_line,
                        source_path=path,
                        lines=tuple(current_lines),
                        variants=_collect_labels(current_lines, "Variant: "),
                        versions=_collect_labels(current_lines, "Version: "),
                    )
                )

                if marker == "]],[[":
                    current_lines = []
                    current_start_line = line_number + 1
                else:
                    current_lines = None
                    current_start_line = None
                continue

            if current_lines is not None:
                current_lines.append(line)

    if current_lines is not None:
        raise ValueError("Unterminated unique block")

    return tuple(blocks)


def parse_mod_line(
        line: str,
        line_number: int,
        *,
        mod_group: str = "explicit"
) -> ModOccurrence | None:
    line_match = MOD_LINE_PATTERN.match(line)

    if line_match is None:
        return None

    prefix = line_match.group("prefix")
    variant_numbers = _extract_tag_numbers(prefix, VARIANT_TAG_PATTERN)
    version_numbers = _extract_tag_numbers(prefix, VERSION_TAG_PATTERN)

    id_start_index, id_end_index = line_match.span("mod_id")

    return ModOccurrence(
        line_number=line_number,
        raw_line=line,
        mod_id=line_match.group("mod_id"),
        id_start_index=id_start_index,
        id_end_index=id_end_index,
        variant_numbers=variant_numbers,
        version_numbers=version_numbers,
        mod_group=mod_group,
    )

def is_historical_variant(label: str) -> bool:
    label = label.strip()

    if re.search(r"\bpre\s+\d", label, re.IGNORECASE):
        return True

    return re.fullmatch(
        r"\d+\.\d+\.\d+[a-zA-Z]?\.?",
        label,
    ) is not None

def _variant_numbers_apply_to_current(
            block: UniqueBlock,
            variant_numbers: tuple[int, ...],
    ) -> bool:
        if not variant_numbers:
            return True

        if any(n < 1 or n > len(block.variants) for n in variant_numbers):
            return False

        labels = [block.variants[n - 1].strip() for n in variant_numbers]

        if not all(labels):
            return False
        return any(not is_historical_variant(label) for label in labels)

def _selection_applies_to_current(
        block: UniqueBlock,
        version_numbers: tuple[int, ...],
        variant_numbers: tuple[int, ...],
) -> bool:
    if not block.versions:
        return not version_numbers and _variant_numbers_apply_to_current(
            block, variant_numbers
        )

    current_versions = {
        number
        for number, label in enumerate(block.versions, start=1)
        if label.strip().casefold() == "current"
    }

    if len(current_versions) != 1:
        return False

    if any(n < 1 or n > len(block.versions) for n in version_numbers):
        return False

    if version_numbers and current_versions.isdisjoint(version_numbers):
        return False

    return all(1 <= n <= len(block.variants) for n in variant_numbers)

def find_mod_occurrences(
        block: UniqueBlock,
        known_mod_ids: Collection[str],
) -> tuple[ModOccurrence, ...]:
    occurrences: list[ModOccurrence] = []
    remaining_implicits = 0

    for offset, line in enumerate(block.lines):
        if remaining_implicits > 0:
            mod_group = "implicit"
            remaining_implicits -= 1
        elif line.startswith("Implicits: "):
            remaining_implicits = int(line.removeprefix("Implicits: "))
            continue
        else:
            mod_group = "explicit"

        occurrence = parse_mod_line(
            line,
            line_number=block.start_line + offset,
            mod_group=mod_group,
        )

        if (
            occurrence is not None
            and occurrence.mod_id in known_mod_ids
        ):
            occurrences.append(occurrence)

    return tuple(occurrences)


def applies_to_current_variant(
    block: UniqueBlock,
    occurrence: ModOccurrence,
) -> bool:
    return _selection_applies_to_current(
        block,
        occurrence.version_numbers,
        occurrence.variant_numbers,
    )


def find_current_base_types(
    block: UniqueBlock,
    known_base_types: Collection[str],
) -> tuple[str, ...]:
    current_base_types: list[str] = []

    for line in block.lines[1:]:
        line_match = DECORATED_TEXT_PATTERN.match(line)

        if line_match is None:
            continue

        base_type = line_match.group("text")

        if base_type not in known_base_types:
            continue

        variant_numbers = _extract_tag_numbers(
            line_match.group("prefix"),
            VARIANT_TAG_PATTERN
        )
        version_numbers = _extract_tag_numbers(
            line_match.group("prefix"),
            VERSION_TAG_PATTERN
        )

        if _selection_applies_to_current(
            block,
            version_numbers,
            variant_numbers,
        ):
            current_base_types.append(base_type)

    return tuple(current_base_types)