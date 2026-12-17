import struct
from pathlib import Path

from .granted_skill_loader import (
    HEADER,
    NULL_REFS,
    read_dat_layout,
    read_mod_id,
)
from .models import ModStat


COMMON_SLOTS = (
    (30, 126),
    (46, 134),
    (62, 142),
    (78, 150),
)

SLOT_OFFSETS = {
    677: COMMON_SLOTS + ((286, 278), (390, 382)),
    693: COMMON_SLOTS + ((302, 294), (406, 398)),
}


def read_stat_slots(
    row: bytes,
) -> tuple[tuple[int, int, int], ...]:
    offsets = SLOT_OFFSETS.get(len(row))

    if offsets is None:
        raise ValueError(
            f"Unsupported modifier row size: {len(row)}"
        )

    slots: list[tuple[int, int, int]] = []

    for index, (ref_offset, value_offset) in enumerate(offsets):
        ref, = struct.unpack_from("<Q", row, ref_offset)

        if ref in NULL_REFS:
            continue

        if len(slots) != index:
            raise ValueError(
                "Missing stat before an occupied slot"
            )

        low, high = struct.unpack_from("<ii", row, value_offset)

        if low > high:
            raise ValueError("Invalid stat range")

        slots.append((ref, low, high))

    return tuple(slots)

def load_mod_stats(
        balance_directory: Path,
) -> dict[str, tuple[ModStat, ...]]:
    mods_path = balance_directory / "mods.datc64"
    stats_path = balance_directory / "stats.datc64"

    if not mods_path.is_file() or not stats_path.is_file():
        return {}

    mods = mods_path.read_bytes()
    stats = stats_path.read_bytes()

    mod_layout = read_dat_layout(mods)
    stat_layout = read_dat_layout(stats)

    if stat_layout.row_size != 106:
        raise ValueError(
            f"Unsupported stat row size: {stat_layout.row_size}"
        )

    catalog: dict[str, tuple[ModStat, ...]] = {}

    for index in range(mod_layout.row_count):
        mod_id = read_mod_id(mods, mod_layout, index)

        if mod_id in catalog:
            raise ValueError(f"Duplicate mod ID: {mod_id}")

        start = HEADER.size + index * mod_layout.row_size
        row = mods[start:start + mod_layout.row_size]

        values: list[ModStat] = []

        for ref, low, high in read_stat_slots(row):
            if ref >= stat_layout.row_count:
                raise ValueError(
                    f"Invalid stat reference {ref} on {mod_id}"
                )

            stat_id = read_mod_id(stats, stat_layout, ref)
            values.append(ModStat(stat_id, low, high))

        catalog[mod_id] = tuple(values)

    return catalog