import struct
from dataclasses import dataclass
from pathlib import Path


HEADER = struct.Struct("<I")
STRING_OFFSET = struct.Struct("<Q")
MARKER = b"\xBB" * 8
GRANTED_SKILL_ROW = struct.Struct("<Q8xQ8x")
NULL_REFS = frozenset({0xFEFEFEFE, 0xFEFEFEFEFEFEFEFE})


@dataclass(frozen=True)
class DatLayout:
    row_count: int
    row_size: int
    data_offset: int


def read_dat_layout(raw: bytes) -> DatLayout:
    if len(raw) < HEADER.size:
        raise ValueError("Incomplete DAT header")

    row_count, = HEADER.unpack_from(raw)

    if row_count == 0:
        raise ValueError("Expected a non-empty DAT table")

    data_offset = raw.find(MARKER, HEADER.size)

    if data_offset == -1:
        raise ValueError("Missing DAT data marker")

    record_bytes = data_offset - HEADER.size
    row_size, remainder = divmod(record_bytes, row_count)

    if row_size == 0 or remainder != 0:
        raise ValueError("Invalid DAT row size")

    return DatLayout(
        row_count=row_count,
        row_size=row_size,
        data_offset=data_offset,
    )

def read_granted_skill_refs(
        raw: bytes,
) -> tuple[tuple[int, int], ...]:
    layout = read_dat_layout(raw)

    if layout.row_size != GRANTED_SKILL_ROW.size:
        raise ValueError(
            f"Expected {GRANTED_SKILL_ROW.size} bytes per granted skill row, "
            f"got {layout.row_size}"
        )

    rows = memoryview(raw)[HEADER.size:layout.data_offset]

    return tuple (
        (mod_ref, skill_ref)
        for mod_ref, skill_ref in GRANTED_SKILL_ROW.iter_unpack(rows)
        if mod_ref not in NULL_REFS and skill_ref not in NULL_REFS
    )

def read_mod_id(
        raw: bytes,
        layout: DatLayout,
        mod_ref: int,
) -> str:
    if not 0 <= mod_ref < layout.row_count:
        raise ValueError(f"Invalid modifier reference {mod_ref}")

    if layout.row_size < STRING_OFFSET.size:
        raise ValueError("Modifier row is too small for a string offset")

    row_start = HEADER.size + mod_ref * layout.row_size

    if row_start + STRING_OFFSET.size > len(raw):
        raise ValueError("Truncated modifier row")

    offset, = STRING_OFFSET.unpack_from(raw, row_start)

    if offset < len(MARKER) or offset % 2:
        raise ValueError(f"Invalid modifier string offset {offset}")

    start = layout.data_offset + offset

    if start + 2 > len(raw):
        raise ValueError("Modifier string starts outside the data")

    for end in range(start, len(raw) - 1, 2):
        if raw[end:end + 2] == b"\x00\x00":
            if end == start:
                raise ValueError("Empty modifier ID")

            return raw[start:end].decode("utf-16-le")

    raise ValueError("Unterminated modifier ID")

def load_granted_skill_ids(
        balance_directory: Path,
) -> frozenset[str]:
    grants_path = balance_directory / "modgrantedskills.datc64"
    mods_path = balance_directory / "mods.datc64"

    if not grants_path.is_file() or not mods_path.is_file():
        return frozenset()

    refs = read_granted_skill_refs(grants_path.read_bytes())
    mods = mods_path.read_bytes()
    layout = read_dat_layout(mods)

    return frozenset(
        read_mod_id(mods, layout, mod_ref)
        for mod_ref, _ in refs
    )

def load_binary_mod_ids(
        balance_directory: Path,
) -> frozenset[str]:
    mods_path = balance_directory / "mods.datc64"

    if not mods_path.is_file():
        return frozenset()

    mods = mods_path.read_bytes()
    layout = read_dat_layout(mods)

    return frozenset(
        read_mod_id(mods, layout, row)
        for row in range(layout.row_count)
    )