import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from unique_mod_id_patcher.models import ModStat
from unique_mod_id_patcher.mod_stat_loader import (
    load_mod_stats,
    read_stat_slots,
)


class ModStatLoaderTests(unittest.TestCase):
    def test_reads_both_row_layouts(self) -> None:
        layouts = (
            (677, 286, 278, 390, 382),
            (693, 302, 294, 406, 398),
        )

        for size, ref5, value5, ref6, value6 in layouts:
            with self.subTest(size=size):
                row = bytearray(size)

                refs = (30, 46, 62, 78, ref5, ref6)
                values = (126, 134, 142, 150, value5, value6)

                for i in range(6):
                    struct.pack_into("<Q", row, refs[i], i)
                    struct.pack_into(
                        "<ii", row, values[i], -10 - i, 20 + i
                    )

                self.assertEqual(
                    read_stat_slots(bytes(row)),
                    (
                        (0, -10, 20),
                        (1, -11, 21),
                        (2, -12, 22),
                        (3, -13, 23),
                        (4, -14, 24),
                        (5, -15, 25),
                    ),
                )

    def test_skips_unused_slots(self) -> None:
        row = bytearray(b"\xFE" * 693)

        struct.pack_into("<Q", row, 30, 42)
        struct.pack_into("<ii", row, 126, 5, 15)

        self.assertEqual(
            read_stat_slots(bytes(row)),
            ((42, 5, 15),),
        )

    def test_rejects_unknown_row_size(self) -> None:
        with self.assertRaises(ValueError):
            read_stat_slots(bytes(694))

    def _write_tables(self, folder: Path, first_ref: int = 1) -> None:
        marker = b"\xBB" * 8

        life = "life".encode("utf-16-le") + bytes(4)
        mana = "mana".encode("utf-16-le") + bytes(4)

        stats = (
            struct.pack("<I", 2)
            + struct.pack("<Q98x", 8)
            + struct.pack("<Q98x", 8 + len(life))
            + marker + life + mana
        )

        (folder / "stats.datc64").write_bytes(stats)

        row = bytearray(b"\xFE" * 693)

        struct.pack_into("<Q", row, 0, 8)
        struct.pack_into("<Q", row, 30, first_ref)
        struct.pack_into("<ii", row, 126, -10, 20)
        struct.pack_into("<Q", row, 46, 0)
        struct.pack_into("<ii", row, 134, 5, 15)

        name = "ExampleMod".encode("utf-16-le") + bytes(4)

        mods = struct.pack("<I", 1) + row + marker + name

        (folder / "mods.datc64").write_bytes(mods)

    def test_load_mod_stats_preserves_slot_order(self) -> None:
        with TemporaryDirectory() as folder:
            balance = Path(folder)
            self._write_tables(balance)

            catalog = load_mod_stats(balance)

        self.assertEqual(
            catalog,
            {
                "ExampleMod": (
                    ModStat("mana", -10, 20),
                    ModStat("life", 5, 15),
                ),
            },
        )

    def test_load_mod_stats_rejects_invalid_reference(self) -> None:
        with TemporaryDirectory() as folder:
            balance = Path(folder)

            self._write_tables(balance, first_ref=2)

            with self.assertRaises(ValueError):
                load_mod_stats(balance)

    def test_load_mod_stats_missing_files(self) -> None:
        with TemporaryDirectory() as folder:
            balance = Path(folder)

            self.assertEqual(load_mod_stats(balance), {})

            (balance / "mods.datc64").touch()

            self.assertEqual(load_mod_stats(balance), {})


if __name__ == "__main__":
    unittest.main()