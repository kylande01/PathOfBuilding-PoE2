import re
import struct
from collections.abc import Iterator
from pathlib import Path

from .granted_skill_loader import (
    HEADER,
    MARKER,
    NULL_REFS,
    read_dat_layout,
    read_mod_id,
)


BASE_PATTERN = re.compile(r'itemBases\["([^"]+)"\]\s*=\s*\{')
FIELD_PATTERN = re.compile(r'(name|implicit)\s*=\s*"([^"]*)",?')
IMPLICIT_LIST_OFFSET = 68
MOD_REF = struct.Struct("<Q8x")

def read_base_implicit_refs(
    raw: bytes,
) -> tuple[tuple[int, ...], ...]:
    layout = read_dat_layout(raw)

    if layout.row_size not in (360, 365):
        raise ValueError(
            f"Unsupported BaseItemTypes row size: {layout.row_size}"
        )

    rows: list[tuple[int, ...]] = []

    for index in range(layout.row_count):
        row_start = HEADER.size + index * layout.row_size

        count, offset = struct.unpack_from(
            "<QQ",
            raw,
            row_start + IMPLICIT_LIST_OFFSET,
        )

        if count == 0:
            rows.append(())
            continue

        start = layout.data_offset + offset
        end = start + count * MOD_REF.size

        if offset < len(MARKER) or end > len(raw):
            raise ValueError(
                f"Invalid implicit list at base row {index}"
            )

        refs = tuple(
            ref for (ref,) in MOD_REF.iter_unpack(raw[start:end])
        )

        if any(ref in NULL_REFS for ref in refs):
            raise ValueError(
                f"Null implicit reference at base row {index}"
            )

        rows.append(refs)

    return tuple(rows)

def read_base_implicit_ids(
    base_raw: bytes,
    mods_raw: bytes,
) -> dict[str, tuple[str, ...]]:
    base_layout = read_dat_layout(base_raw)
    mods_layout = read_dat_layout(mods_raw)
    result: dict[str, tuple[str, ...]] = {}

    for index, refs in enumerate(read_base_implicit_refs(base_raw)):
        base_id = read_mod_id(base_raw, base_layout, index)

        if base_id in result:
            raise ValueError(f"Duplicate base ID: {base_id}")

        result[base_id] = tuple(
            read_mod_id(mods_raw, mods_layout, ref)
            for ref in refs
        )

    return result

def _read_bases(
    path: Path,
) -> Iterator[tuple[str, str, tuple[str, ...], bool]]:
    base_id: str | None = None
    name: str | None = None
    implicits: tuple[str, ...] = ()
    hidden = False

    with path.open(encoding="utf-8") as source:
        for raw_line in source:
            line = raw_line.strip()

            if line.startswith("itemBases["):
                header = BASE_PATTERN.fullmatch(line)
                base_id = header.group(1) if header else None
                name = None
                implicits = ()
                hidden = False
                continue

            if line == "}":
                if name is not None and base_id is not None:
                    yield base_id, name, implicits, hidden
                name = None
                continue

            if line == "hidden = true,":
                hidden = True
                continue

            match = FIELD_PATTERN.fullmatch(line)

            if match is None:
                continue

            field, value = match.groups()

            if field == "name":
                name = value
            else:
                implicits = tuple(
                    part for part in value.split(r"\n")
                    if part
                )

def load_base_implicits(
    directory: Path,
    *,
    ids_by_base: dict[str, tuple[str, ...]] | None = None,
) -> dict[str, tuple[str, ...]]:
    visible: dict[str, set[tuple[str, ...] | None]] = {}
    hidden: dict[str, set[tuple[str, ...] | None]] = {}

    for path in sorted(directory.glob("*.lua")):
        for base_id, name, lines, is_hidden in _read_bases(path):
            index = hidden if is_hidden else visible
            value = lines if ids_by_base is None else ids_by_base.get(base_id)
            index.setdefault(name, set()).add(value)

    result: dict[str, tuple[str, ...]] = {}

    for name, choices in (hidden | visible).items():
        if len(choices) == 1:
            choice = next(iter(choices))
            if choice is not None:
                result[name] = choice

    return result