import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from unique_mod_id_patcher.patcher import (
    write_mod_matches_to_file,
    apply_mod_matches_to_text,
    apply_mod_match_to_line,
    apply_mod_match_to_text,
    replace_mod_id_in_line,
)
from unique_mod_id_patcher.unique_lua_loader import parse_mod_line
from unique_mod_id_patcher.models import (
    ModMatch,
    ModMatchStatus,
    ModOccurrence,
    UniqueBlock,
)
from unique_mod_id_patcher import patcher
from unittest.mock import patch
from unique_mod_id_patcher.unique_lua_loader import load_unique_blocks


class PatcherTests(unittest.TestCase):
    def test_replaces_only_mod_id_in_decorated_line(self) -> None:
        line = "{variant:2}OldMod[20,20]"
        occurrence = parse_mod_line(line, line_number=17)

        self.assertIsNotNone(occurrence)
        assert occurrence is not None

        patched_line = replace_mod_id_in_line(
            line,
            occurrence,
            replacement_id="NewMod",
        )

        self.assertEqual(
            patched_line,
            "{variant:2}NewMod[20,20]",
        )

    def test_rejects_a_source_line_that_changed_after_analysis(self) -> None:
        original_line = "{variant:2}OldMod[20,20]"
        occurrence = parse_mod_line(
            original_line,
            line_number=10,
        )

        assert occurrence is not None

        changed_line = "{variant:2}SomeoneElse[20,20]"

        with self.assertRaisesRegex(ValueError, "Source line"):
            replace_mod_id_in_line(
                changed_line,
                occurrence,
                "NewMod",
            )

    def test_rejects_an_invalid_mod_id_span(self) -> None:
        line = "{variant:2}OldMod[20,20]"
        occurrence = ModOccurrence(
            line_number=10,
            raw_line=line,
            mod_id="OldMod",
            id_start_index=0,
            id_end_index=6,
            variant_numbers=(2,),
        )

        with self.assertRaisesRegex(ValueError, "ID span"):
            replace_mod_id_in_line(
                line,
                occurrence,
                "NewMod",
            )

    def test_rejects_an_invalid_replacement_id(self) -> None:
        line = "{variant:2}OldMod[20,20]"
        occurrence = parse_mod_line(line, line_number=10)

        assert occurrence is not None

        with self.assertRaisesRegex(ValueError, "Replacement ID"):
            replace_mod_id_in_line(
                line,
                occurrence,
                "NewMod\nInjectedLine",
            )

    def test_applies_a_classified_replacement_to_a_line(self) -> None:
        line = "{variant:2}OldMod[20,20]"
        occurrence = parse_mod_line(line, line_number=10)

        assert occurrence is not None

        match = ModMatch(
            occurrence=occurrence,
            status=ModMatchStatus.REPLACEMENT,
            candidate_ids=("NewMod",),
        )

        patched_line = apply_mod_match_to_line(line, match)

        self.assertEqual(
            patched_line,
            "{variant:2}NewMod[20,20]",
        )

    def test_refuses_to_apply_an_already_current_match(self) -> None:
        line = "CurrentMod"
        occurrence = parse_mod_line(line, line_number=10)

        assert occurrence is not None

        match = ModMatch(
            occurrence=occurrence,
            status=ModMatchStatus.ALREADY_CURRENT,
            candidate_ids=("CurrentMod",),
        )

        with self.assertRaisesRegex(
            ValueError,
            "not a replacement",
        ):
            apply_mod_match_to_line(line, match)

    def test_refuses_replacement_with_multiple_candidates(self) -> None:
        line = "OldMod"
        occurrence = parse_mod_line(line, line_number=10)

        assert occurrence is not None

        match = ModMatch(
            occurrence=occurrence,
            status=ModMatchStatus.REPLACEMENT,
            candidate_ids=("NewMod", "OtherMod"),
        )

        with self.assertRaisesRegex(
            ValueError,
            "exactly one candidate",
        ):
            apply_mod_match_to_line(line, match)

    def test_applies_one_match_without_changing_line_endings(self) -> None:
        source_text = (
            "return {\r\n"
            "[[\r\n"
            "Example Boots\r\n"
            "{variant:2}OldMod[20,20]\r\n"
            "]],\r\n"
            "}\r\n"
        )
        line = "{variant:2}OldMod[20,20]"
        occurrence = parse_mod_line(line, line_number=4)

        assert occurrence is not None

        match = ModMatch(
            occurrence=occurrence,
            status=ModMatchStatus.REPLACEMENT,
            candidate_ids=("NewMod",),
        )

        patched_text = apply_mod_match_to_text(
            source_text,
            match,
        )

        self.assertEqual(
            patched_text,
            (
                "return {\r\n"
                "[[\r\n"
                "Example Boots\r\n"
                "{variant:2}NewMod[20,20]\r\n"
                "]],\r\n"
                "}\r\n"
            ),
        )

    def test_applies_multiple_replacements_as_one_batch(self) -> None:
        source_text = (
            "OldFirst\r\n"
            "OldSecond\r\n"
        )

        first_occurrence = parse_mod_line(
            "OldFirst",
            line_number=1,
        )
        second_occurrence = parse_mod_line(
            "OldSecond",
            line_number=2,
        )

        assert first_occurrence is not None
        assert second_occurrence is not None

        matches = (
            ModMatch(
                occurrence=first_occurrence,
                status=ModMatchStatus.REPLACEMENT,
                candidate_ids=("NewFirst",),
            ),
            ModMatch(
                occurrence=second_occurrence,
                status=ModMatchStatus.REPLACEMENT,
                candidate_ids=("NewSecond",),
            ),
        )

        patched_text = apply_mod_matches_to_text(
            source_text,
            matches,
        )

        self.assertEqual(
            patched_text,
            (
                "NewFirst\r\n"
                "NewSecond\r\n"
            ),
        )

    def test_writes_batch_to_file_and_preserves_crlf(self) -> None:
        source_bytes = b"OldFirst\r\nOldSecond\r\n"

        first_occurrence = parse_mod_line(
            "OldFirst",
            line_number=1,
        )
        second_occurrence = parse_mod_line(
            "OldSecond",
            line_number=2,
        )

        assert first_occurrence is not None
        assert second_occurrence is not None

        matches = (
            ModMatch(
                occurrence=first_occurrence,
                status=ModMatchStatus.REPLACEMENT,
                candidate_ids=("NewFirst",),
            ),
            ModMatch(
                occurrence=second_occurrence,
                status=ModMatchStatus.REPLACEMENT,
                candidate_ids=("NewSecond",),
            ),
        )

        with TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "boots.lua"
            path.write_bytes(source_bytes)

            write_mod_matches_to_file(path, matches)

            self.assertEqual(
                path.read_bytes(),
                b"NewFirst\r\nNewSecond\r\n",
            )

    def test_version_preview_preserves_neighbors(self) -> None:
        block = UniqueBlock("Ring", 3, ("Ring", "Gold Ring", "OldMod"), ())

        preview = (
            "Ring",
            "Gold Ring",
            "Version: Pre 1.0.0",
            "Version: Current",
            "{version:1}OldMod",
            "{version:2}NewMod",
        )

        for ending in ("\n", "\r\n"):
            with self.subTest(ending=ending):
                def wrap(lines: tuple[str, ...]) -> str:
                    return ending.join(("Before", "]],[[", *lines, "]],[[", "After"))

                self.assertEqual(
                    patcher.apply_version_preview_to_text(
                        wrap(block.lines), block, preview,
                    ),
                    wrap(preview),
                )

    def test_version_preview_rejects_stale_block(self) -> None:
        block = UniqueBlock("Ring", 2, ("Ring", "Gold Ring", "OldMod"), ())
        source = "[[\nRing\nGold Ring\nEditedMod\n]],\n"

        with self.assertRaises(ValueError):
            patcher.apply_version_preview_to_text(
                source, block, ("Ring", "Gold Ring", "NewMod"),
            )

    def test_version_batch_preserves_positions(self) -> None:
        a = UniqueBlock("A", 2, ("A", "Ring", "OldA"), ())
        b = UniqueBlock("B", 6, ("B", "Belt", "OldB"), ())

        source = "\r\n".join(("[[", *a.lines, "]],[[", *b.lines, "]],"))
        first = (*a.lines, "ExtraA")
        second = ("B", "Belt", "NewB")

        expected = "\r\n".join(("[[", *first, "]],[[", *second, "]],"))
        batch = ((a, first), (b, second))

        for order in (batch, batch[::-1]):
            self.assertEqual(
                patcher.apply_version_previews_to_text(source, order),
                expected,
            )

    def test_version_batch_rejects_duplicate(self) -> None:
        block = UniqueBlock("A", 2, ("A", "Ring", "OldA"), ())
        source = "[[\nA\nRing\nOldA\n]],\n"
        entry = (block, block.lines)

        with self.assertRaisesRegex(ValueError, "overlap"):
            patcher.apply_version_previews_to_text(source, (entry, entry))

    def test_version_batch_rejects_mixed_files(self) -> None:
        a = UniqueBlock("A", 2, ("A", "Ring", "OldA"), (), source_path=Path("a.lua"))
        b = UniqueBlock("B", 6, ("B", "Belt", "OldB"), (), source_path=Path("b.lua"))

        source = "\n".join(("[[", *a.lines, "]],[[", *b.lines, "]],"))

        with self.assertRaisesRegex(ValueError, "source file"):
            patcher.apply_version_previews_to_text(
                source, ((a, a.lines), (b, b.lines)),
            )

class VersionWriterTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        self.path = Path(folder.name) / "ring.lua"
        self.original = b"[[\r\nA\r\nRing\r\nOldMod\r\n]],\r\n"
        self.path.write_bytes(self.original)

        block, = load_unique_blocks(self.path)

        self.preview = (
            "A", "Ring", "Version: Pre 1.0.0", "Version: Current",
            "{version:1}OldMod", "{version:2}NewMod",
        )

        self.batch = ((block, self.preview),)

    def test_write_versions_preserves_crlf(self) -> None:
        patcher.write_version_previews_to_file(self.path, self.batch)
        expected = "\r\n".join(("[[", *self.preview, "]],", ""))
        self.assertEqual(self.path.read_bytes(), expected.encode("utf-8"))

    def test_write_versions_rejects_wrong_file(self) -> None:
        other = self.path.with_name("other.lua")
        other.write_bytes(self.original)

        with self.assertRaises(ValueError):
            patcher.write_version_previews_to_file(other, self.batch)

        self.assertEqual(other.read_bytes(), self.original)

    def test_write_versions_cleans_up_on_failure(self) -> None:
        with patch.object(patcher.os, "replace", side_effect=OSError):
            with self.assertRaises(OSError):
                patcher.write_version_previews_to_file(self.path, self.batch)

        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_write_versions_preserves_concurrent_edit(self) -> None:
        edited = self.original.replace(b"OldMod", b"ManualEdit")

        with patch.object(
            patcher.shutil, "copymode",
            side_effect=lambda *_: self.path.write_bytes(edited),
        ):
            with self.assertRaises(ValueError):
                patcher.write_version_previews_to_file(self.path, self.batch)

        self.assertEqual(self.path.read_bytes(), edited)

    def _two_files(self):
        other = self.path.with_name("second.lua")
        other.write_bytes(self.original)
        block, = load_unique_blocks(other)
        backup = self.path.parent / "backup"
        return other, backup, self.batch + ((block, self.preview),)

    def test_multi_file_backups(self) -> None:
        other, backup, batch = self._two_files()
        paths = patcher.write_version_batch(batch, backup)

        self.assertEqual(set(paths), {self.path, other})

        for path in paths:
            self.assertEqual((backup / path.name).read_bytes(), self.original)
            self.assertIn(b"Version: Current", path.read_bytes())

    def test_multi_file_stale_block(self) -> None:
        other, backup, batch = self._two_files()
        other.write_bytes(self.original.replace(b"OldMod", b"Edited"))

        with self.assertRaises(ValueError):
            patcher.write_version_batch(batch, backup)

        self.assertFalse(backup.exists())
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_multi_file_rollback(self) -> None:
        other, backup, batch = self._two_files()
        real_replace = patcher.os.replace

        def fail_second(src: Path, dst: Path) -> None:
            if dst == other:
                raise OSError("Second file failed")
            real_replace(src, dst)

        with patch.object(patcher.os, "replace", side_effect=fail_second):
            with self.assertRaisesRegex(OSError, "Second file failed"):
                patcher.write_version_batch(batch, backup)

        for path in (self.path, other):
            self.assertEqual(path.read_bytes(), self.original)
            self.assertEqual((backup / path.name).read_bytes(), self.original)

    def test_multi_file_protects_manual_edit(self) -> None:
        other, backup, batch = self._two_files()
        real_replace = patcher.os.replace

        def edit_then_fail(src: Path, dst: Path) -> None:
            if dst == other:
                self.path.write_bytes(b"Manual edit")
                raise OSError("Second file failed")
            real_replace(src, dst)

        with patch.object(patcher.os, "replace", side_effect=edit_then_fail):
            with self.assertRaises(RuntimeError):
                patcher.write_version_batch(batch, backup)

        self.assertEqual(self.path.read_bytes(), b"Manual edit")
        self.assertEqual((backup / self.path.name).read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()