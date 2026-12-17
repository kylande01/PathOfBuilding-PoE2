import unittest

from unique_mod_id_patcher.gui_model import (
    AMBIGUOUS_UNIQUE,
    build_result_rows,
    collect_selected_replacements,
)
from unique_mod_id_patcher.models import (
    BlockAnalysis,
    ModMatch,
    ModMatchStatus,
    ModOccurrence,
    UniqueBlock,
    UniqueItem,
    ImplicitVerdict,
    ItemComparison,
    PatchAnalysis,
    UniqueMod,
)
from dataclasses import replace
from pathlib import Path
from unique_mod_id_patcher import gui_model, matcher


class GuiModelTests(unittest.TestCase):
    def test_builds_patchable_and_identity_issue_rows(self) -> None:
        occurrence = ModOccurrence(
            line_number=10,
            raw_line="OldMod",
            mod_id="OldMod",
            id_start_index=0,
            id_end_index=6,
            variant_numbers=(),
        )
        replacement = ModMatch(
            occurrence=occurrence,
            status=ModMatchStatus.REPLACEMENT,
            candidate_ids=("NewMod",),
        )
        unique = UniqueItem(
            name="Example Boots",
            base_type="Iron Greaves",
            vestigial_observed=False,
            mods=(),
        )
        replacement_analysis = BlockAnalysis(
            block=UniqueBlock(
                name="Example Boots",
                start_line=5,
                lines=("Example Boots", "Iron Greaves", "OldMod"),
                variants=(),
            ),
            unique_candidates=(unique,),
            mod_matches=(replacement,),
        )
        ambiguous_analysis = BlockAnalysis(
            block=UniqueBlock(
                name="Ambiguous Boots",
                start_line=20,
                lines=("Ambiguous Boots", "Iron Greaves"),
                variants=(),
            ),
            unique_candidates=(unique, unique),
            mod_matches=(),
        )

        rows = build_result_rows(
            (replacement_analysis, ambiguous_analysis)
        )

        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0].is_patchable)
        self.assertEqual(rows[0].proposed_mod_id, "NewMod")
        self.assertEqual(rows[1].status, AMBIGUOUS_UNIQUE)
        self.assertFalse(rows[1].is_patchable)

        selected_matches = collect_selected_replacements(
            rows,
            {rows[0].key, rows[1].key},
        )
        self.assertEqual(selected_matches, (replacement,))

class VersionRowTests(unittest.TestCase):
    def setUp(self) -> None:
        old = UniqueItem("A", "Ring", False, ())
        new = replace(old, mods=(UniqueMod("explicit", "NewMod", ()),))
        block = UniqueBlock("A", 2, ("A", "Ring"), (), source_path=Path("ring.lua"))

        self.pair = ItemComparison(
            block, old, new,
            matcher.compare_explicit_mod_ids(old, new),
            matcher.compare_implicit_mod_ids(old, new),
            ImplicitVerdict.MATCH,
            ("A", "Ring", "Version: Pre 1.0.0", "Version: Current", "{version:2}NewMod"),
        )

    def test_version_rows_select_only_checked_items(self) -> None:
        block = replace(self.pair.block, source_path=Path("other.lua"))
        other = replace(self.pair, block=block)

        rows = gui_model.build_version_rows(
            PatchAnalysis((self.pair, other), (), ())
        )

        self.assertEqual(gui_model.collect_version_edits(rows, set()), ())
        self.assertEqual(
            gui_model.collect_version_edits(rows, {rows[1].key}),
            ((block, other.version_preview),),
        )

    def test_version_rows_keep_review_items_read_only(self) -> None:
        for pair in (
            replace(self.pair, version_preview=None),
            replace(self.pair, implicit_id_verdict=ImplicitVerdict.MISMATCH),
            replace(self.pair, implicit_id_verdict=ImplicitVerdict.UNKNOWN),
            replace(self.pair, implicit_id_verdict=ImplicitVerdict.CHARM_SLOT_REVIEW),
        ):
            rows = gui_model.build_version_rows(
                PatchAnalysis((pair,), (), ())
            )

            self.assertFalse(rows[0].is_patchable)
            self.assertEqual(
                gui_model.collect_version_edits(rows, {rows[0].key}),
                (),
            )

    def test_unchanged_implicit_reviews(self) -> None:
        old = self.pair.previous
        same = replace(
            self.pair, current=old, version_preview=None,
            explicit_diff=matcher.compare_explicit_mod_ids(old, old),
        )

        for verdict, label in (
            (ImplicitVerdict.MATCH, "Match"),
            (ImplicitVerdict.MISMATCH, "Mismatch"),
            (ImplicitVerdict.CHARM_SLOT_REVIEW, "Charm slot review"),
            (ImplicitVerdict.UNKNOWN, "Unknown"),
        ):
            with self.subTest(verdict=verdict):
                pair = replace(same, implicit_id_verdict=verdict)
                row = gui_model.VersionRow(pair)
                self.assertEqual(row.implicit_status, label)

                rows = gui_model.build_version_rows(
                    PatchAnalysis((pair,), (), ())
                )
                self.assertEqual(
                    rows, () if verdict is ImplicitVerdict.MATCH else (row,)
                )

if __name__ == "__main__":
    unittest.main()
