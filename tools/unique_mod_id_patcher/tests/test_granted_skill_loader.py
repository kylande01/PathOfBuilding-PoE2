import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from unique_mod_id_patcher.granted_skill_loader import (
    load_granted_skill_ids,
    read_dat_layout,
    read_granted_skill_refs,
    read_mod_id,
)



MARKER = b"\xBB" * 8



class GrantedSkillLoaderTests(unittest.TestCase):
    def test_reads_dat_layout(self) -> None:
        header = struct.pack("<I", 2)
        rows = bytes(64)
        raw = header + rows + MARKER + b"extra data"

        layout = read_dat_layout(raw)

        self.assertEqual(layout.row_count, 2)
        self.assertEqual(layout.row_size, 32)
        self.assertEqual(layout.data_offset, 68)

    def test_rejects_missing_marker(self) -> None:
        raw = struct.pack("<I", 2) + bytes(64)

        with self.assertRaises(ValueError):
            read_dat_layout(raw)

    def test_rejects_uneven_rows(self) -> None:
        raw = struct.pack("<I", 2) + bytes(63) + MARKER

        with self.assertRaises(ValueError):
            read_dat_layout(raw)

    def test_reads_granted_skill_refs(self) -> None:
        header = struct.pack("<I", 2)

        first = struct.pack("<QQQQ", 0, 0, 645, 0)
        second = struct.pack("<QQQQ", 4541, 0, 691, 0)

        raw = header + first + second + MARKER + b"extra data"

        refs = read_granted_skill_refs(raw)

        self.assertEqual(
            refs,
            ((0, 645), (4541, 691)),
        )

    def test_skips_null_granted_skill_refs(self) -> None:
        header = struct.pack("<I", 3)

        missing_mod = struct.pack("<QQQQ", 0xFEFEFEFEFEFEFEFE, 0, 12, 0)
        missing_skill = struct.pack("<QQQQ", 34, 0, 0xFEFEFEFE, 0)
        valid = struct.pack("<QQQQ", 56, 0, 78, 0)

        raw = header + missing_mod + missing_skill + valid + MARKER

        self.assertEqual(
            read_granted_skill_refs(raw),
            ((56, 78),),
        )

    def test_rejects_wrong_granted_skill_row_size(self) -> None:
        raw = struct.pack("<I", 2) + bytes(32) + MARKER

        with self.assertRaises(ValueError):
            read_granted_skill_refs(raw)

    def test_mod_id_follows_row_offset(self) -> None:
        first = "FirstMod".encode("utf-16-le") + bytes(4)
        second = "SecondMod".encode("utf-16-le") + bytes(4)

        row_0 = struct.pack("<Q3x", len(MARKER))
        row_1 = struct.pack("<Q3x", len(MARKER) + len(first))

        raw = (
            struct.pack("<I", 2)
            + row_0
            + row_1
            + MARKER
            + first
            + second
        )

        layout = read_dat_layout(raw)

        self.assertEqual(read_mod_id(raw, layout, 1), "SecondMod")
        self.assertEqual(read_mod_id(raw, layout, 0), "FirstMod")

    def test_mod_id_rejects_invalid_reference(self) -> None:
        raw = (
            struct.pack("<IQ", 1, 8)
            + MARKER
            + "A".encode("utf-16-le")
            + bytes(4)
        )

        layout = read_dat_layout(raw)

        for ref in (-1, 1):
            with self.subTest(ref=ref):
                with self.assertRaises(ValueError):
                    read_mod_id(raw, layout, ref)

    def test_mod_id_rejects_invalid_offset(self) -> None:
        text = "ValidMod".encode("utf-16-le") + bytes(4)

        for offset in (0, 9, 999):
            with self.subTest(offset=offset):
                raw = struct.pack("<IQ", 1, offset) + MARKER + text

                with self.assertRaises(ValueError):
                    read_mod_id(raw, read_dat_layout(raw), 0)

    def test_mod_id_rejects_unterminated_text(self) -> None:
        raw = (
            struct.pack("<IQ", 1, 8)
            + MARKER
            + "NoEnd".encode("utf-16-le")
        )

        with self.assertRaises(ValueError):
            read_mod_id(raw, read_dat_layout(raw), 0)

    def test_load_granted_skill_ids_follows_mod_refs(self) -> None:
        first = "FirstMod".encode("utf-16-le") + bytes(4)
        unused = "UnusedMod".encode("utf-16-le") + bytes(4)
        third = "ThirdMod".encode("utf-16-le") + bytes(4)

        offsets = struct.pack(
            "<QQQ",
            len(MARKER),
            len(MARKER) + len(first),
            len(MARKER) + len(first) + len(unused),
        )

        mods = (
            struct.pack("<I", 3)
            + offsets
            + MARKER
            + first
            + unused
            + third
        )

        grants = (
            struct.pack("<I", 3)
            + struct.pack("<QQQQ", 2, 0, 12, 0)
            + struct.pack("<QQQQ", 0, 0, 34, 0)
            + struct.pack("<QQQQ", 2, 0, 56, 0)
            + MARKER
        )

        with TemporaryDirectory() as folder:
            balance = Path(folder)
            (balance / "mods.datc64").write_bytes(mods)
            (balance / "modgrantedskills.datc64").write_bytes(grants)

            ids = load_granted_skill_ids(balance)

        self.assertIsInstance(ids, frozenset)
        self.assertEqual(ids, {"FirstMod", "ThirdMod"})

    def test_load_granted_skill_ids_rejects_bad_ref(self) -> None:
        mods = (
            struct.pack("<IQ", 1, len(MARKER))
            + MARKER
            + "OnlyMod".encode("utf-16-le")
            + bytes(4)
        )

        grants = struct.pack("<IQQQQ", 1, 1, 0, 12, 0) + MARKER

        with TemporaryDirectory() as folder:
            balance = Path(folder)
            (balance / "mods.datc64").write_bytes(mods)
            (balance / "modgrantedskills.datc64").write_bytes(grants)

            with self.assertRaisesRegex(
                ValueError,
                "Invalid modifier reference 1",
            ):
                load_granted_skill_ids(balance)

    def test_load_granted_skill_ids_missing_files(self) -> None:
        with TemporaryDirectory() as folder:
            balance = Path(folder)

            self.assertEqual(
                load_granted_skill_ids(balance),
                frozenset(),
            )

            (balance / "mods.datc64").touch()

            self.assertEqual(
                load_granted_skill_ids(balance),
                frozenset(),
            )

if __name__ == "__main__":
    unittest.main()