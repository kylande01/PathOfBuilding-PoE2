import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from unique_mod_id_patcher.base_implicit_loader import (
    load_base_implicits,
    read_base_implicit_ids,
    read_base_implicit_refs,
)


class BaseImplicitLoaderTests(unittest.TestCase):
    def setUp(self) -> None:
        with TemporaryDirectory() as folder:
            root = Path(folder)

            (root / "belt.lua").write_text(
                r'''
itemBases["Metadata/Items/Belts/FourBelt5"] = {
    name = "Plate Belt",
    implicit = "+(140-180) to Armour\nHas (1-3) Charm Slot",
    implicitModTypes = { { "defences" }, { "charm" }, },
}
itemBases["Metadata/Items/Belts/Example"] = {
    name = "Example Belt",
    implicitModTypes = { },
}
''',
                encoding="utf-8",
            )

            (root / "body.lua").write_text(
                r'''
itemBases["Metadata/Items/Armours/MailA"] = {
    name = "Tournament Mail",
    implicit = "+(20-25)% to Fire Resistance",
}
itemBases["Metadata/Items/Armours/MailB"] = {
    name = "Tournament Mail",
    implicit = "+(20-25)% to Cold Resistance",
}
itemBases["Metadata/Items/Armours/MailC"] = {
    name = "Simple Mail",
    implicit = "+20 to Armour",
}
''',
                encoding="utf-8",
            )

            (root / "variants.lua").write_text(
                r'''
itemBases["Example/TwinA"] = {
    name = "Twin Mail",
    implicit = "+20 to Armour",
}
itemBases["Example/TwinB"] = {
    name = "Twin Mail",
    implicit = "+20 to Armour",
}
itemBases["Example/Visible"] = {
    name = "Layered Belt",
    implicit = "+30 to Armour",
}
itemBases["Example/Hidden"] = {
    name = "Layered Belt",
    hidden = true,
    implicit = "+10 to Armour",
}
itemBases["Example/HiddenOnly"] = {
    name = "Forgotten Belt",
    hidden = true,
    implicit = "+15 to Armour",
}
''',
                encoding="utf-8",
            )

            self.bases = load_base_implicits(root)
            self.ids = load_base_implicits(root, ids_by_base={
                "Example/Visible": ("VisibleMod",),
                "Example/Hidden": ("HiddenMod",),
                "Example/TwinA": ("FirstMod",),
                "Example/TwinB": ("SecondMod",),
                "Metadata/Items/Belts/Example": (),
            })

    def test_binary_base_prefers_visible_id(self) -> None:
        self.assertEqual(self.ids["Layered Belt"], ("VisibleMod",))

    def test_binary_base_skips_conflicting_ids(self) -> None:
        self.assertNotIn("Twin Mail", self.ids)

    def test_binary_base_distinguishes_empty_from_missing(self) -> None:
        self.assertEqual(self.ids["Example Belt"], ())
        self.assertNotIn("Simple Mail", self.ids)

    def test_splits_implicit_lines_in_order(self) -> None:
        self.assertEqual(
            self.bases["Plate Belt"],
            ("+(140-180) to Armour", "Has (1-3) Charm Slot"),
        )

    def test_keeps_bases_without_implicits_empty(self) -> None:
        self.assertEqual(self.bases["Example Belt"], ())

    def test_skips_conflicting_bases_and_keeps_processing(self) -> None:
        self.assertNotIn("Tournament Mail", self.bases)
        self.assertEqual(
            self.bases["Simple Mail"],
            ("+20 to Armour",),
        )

    def test_keeps_identical_duplicates(self) -> None:
        self.assertEqual(
            self.bases["Twin Mail"],
            ("+20 to Armour",),
        )

    def test_visible_definition_wins_over_later_hidden_one(self) -> None:
        self.assertEqual(
            self.bases["Layered Belt"],
            ("+30 to Armour",),
        )

    def test_uses_hidden_definition_when_only_choice(self) -> None:
        self.assertEqual(
            self.bases["Forgotten Belt"],
            ("+15 to Armour",),
        )

    def test_base_implicit_refs_preserve_row_order(self) -> None:
        marker = b"\xBB" * 8

        refs = struct.pack("<QQQQ", 42, 0, 73, 0)

        for size in (360, 365):
            with self.subTest(row_size=size):
                rows = bytearray(size * 2)

                struct.pack_into(
                    "<QQ",
                    rows,
                    size + 68,
                    2,
                    8,
                )

                raw = struct.pack("<I", 2) + rows + marker + refs

                self.assertEqual(
                    read_base_implicit_refs(raw),
                    ((), (42, 73)),
                )

    def test_base_implicit_refs_reject_truncated_list(self) -> None:
        row = bytearray(365)

        struct.pack_into(
            "<QQ",
            row,
            68,
            2,
            8,
        )

        marker = b"\xBB" * 8

        one_ref = struct.pack("<QQ", 42, 0)

        raw = struct.pack("<I", 1) + row + marker + one_ref

        with self.assertRaises(ValueError):
            read_base_implicit_refs(raw)

    def _implicit_tables(
        self, *entries: tuple[str, tuple[int, ...]]
    ) -> tuple[bytes, bytes]:
        marker = b"\xBB" * 8
        rows = bytearray(365 * len(entries))
        data = bytearray(marker)
        data.extend("Two-Stone Ring".encode("utf-16-le") + bytes(4))

        for index, (base_id, refs) in enumerate(entries):
            start = index * 365
            struct.pack_into("<Q", rows, start, len(data))
            data.extend(base_id.encode("utf-16-le") + bytes(4))
            struct.pack_into("<Q", rows, start + 32, 8)
            struct.pack_into("<QQ", rows, start + 68, len(refs), len(data))

            for ref in refs:
                data.extend(struct.pack("<QQ", ref, 0))

        bases = struct.pack("<I", len(entries)) + rows + data

        mod_ids = ("FireLightning", "ColdLightning", "FireCold")
        mod_rows = bytearray()
        mod_data = bytearray(marker)

        for mod_id in mod_ids:
            mod_rows.extend(struct.pack("<Q", len(mod_data)))
            mod_data.extend(mod_id.encode("utf-16-le") + bytes(4))

        mods = struct.pack("<I", len(mod_ids)) + mod_rows + mod_data

        return bases, mods

    def test_base_implicit_ids_keep_same_name_bases_separate(self) -> None:
        prefix = "Metadata/Items/Rings/FourRing13"

        bases, mods = self._implicit_tables(
            (prefix + "a", (2,)),
            (prefix + "b", (0,)),
            (prefix + "c", (1,)),
        )

        self.assertEqual(
            read_base_implicit_ids(bases, mods),
            {
                prefix + "a": ("FireCold",),
                prefix + "b": ("FireLightning",),
                prefix + "c": ("ColdLightning",),
            },
        )

    def test_base_implicit_ids_reject_duplicate_base_id(self) -> None:
        bases, mods = self._implicit_tables(
            ("A", (0,)),
            ("A", (1,)),
        )

        with self.assertRaises(ValueError):
            read_base_implicit_ids(bases, mods)

    def test_base_implicit_ids_reject_bad_mod_ref(self) -> None:
        bases, mods = self._implicit_tables(("A", (3,)))

        with self.assertRaises(ValueError):
            read_base_implicit_ids(bases, mods)


if __name__ == "__main__":
    unittest.main()