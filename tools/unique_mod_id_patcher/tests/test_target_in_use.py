import unittest

from unique_mod_id_patcher.gui_model import (
    build_result_rows,
    collect_selected_replacements,
)
from unique_mod_id_patcher.matcher import analyze_unique_block
from unique_mod_id_patcher.models import UniqueBlock, UniqueItem, UniqueMod
from unique_mod_id_patcher.report import format_analysis_report

class TargetInUseTests(unittest.TestCase):
    def setUp(self) -> None:
        block = UniqueBlock(
            name="Example Buckler",
            start_line=1,
            variants=("Choice A", "Choice B"),
            lines=(
                "Example Buckler",
                "Array Buckler",
                "{variant:1}OldMod",
                "{variant:2}KeptMod",
                "OldLifeMod",
            ),
        )

        unique = UniqueItem(
            name=block.name,
            base_type="Array Buckler",
            vestigial_observed=False,
            mods=(
                UniqueMod("explicit", "KeptMod", ()),
                UniqueMod("explicit", "NewLifeMod", ()),
            ),
        )

        index = {(unique.name, unique.base_type): (unique,)}

        mod_texts = {
            "OldMod": ("Example text",),
            "KeptMod": ("Example text",),
            "OldLifeMod": ("+20 to maximum Life",),
            "NewLifeMod": ("+20 to maximum Life",),
        }

        self.analyses = (analyze_unique_block(block, index, mod_texts),)

    def test_report_identifies_target_in_use(self) -> None:
        lines = format_analysis_report(self.analyses).splitlines()

        self.assertIn("Replacement candidates: 1", lines)
        self.assertIn("Target in use: 1", lines)
        self.assertIn("Target in use line 3: OldMod -> KeptMod", lines)

    def test_gui_excludes_target_in_use_from_batch(self) -> None:
        rows = build_result_rows(self.analyses)

        by_id = {
            row.existing_mod_id: row
            for row in rows
        }

        blocked = by_id["OldMod"]

        self.assertEqual(blocked.status, "Target in use")
        self.assertEqual(blocked.proposed_mod_id, "KeptMod")
        self.assertFalse(blocked.is_patchable)

        selected = collect_selected_replacements(
            rows,
            {row.key for row in rows},
        )

        self.assertEqual(selected, (by_id["OldLifeMod"].match,))

if __name__ == "__main__":
    unittest.main()