from pathlib import Path
import unittest
from unique_mod_id_patcher.gui_model import (
    build_result_rows,
    collect_selected_replacements,
)
from unique_mod_id_patcher.matcher import analyze_unique_block
from unique_mod_id_patcher.models import UniqueItem, UniqueMod
from unique_mod_id_patcher.report import format_analysis_report
from unique_mod_id_patcher.unique_lua_loader import load_unique_blocks

class VersionReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        path = Path(__file__).parent / "fixtures" / "unique_blocks_with_versions.lua"
        block = load_unique_blocks(path)[0]

        unique = UniqueItem(
            name="Example Jewel",
            base_type="Diamond",
            vestigial_observed=False,
            mods=(
                UniqueMod("explicit", "NewLifeMod", ()),
                UniqueMod("explicit", "NewManaMod", ()),
            ),
        )

        index = {(unique.name, unique.base_type): (unique,)}

        mod_texts = {
            "SharedMod": ("+20 to maximum Life",),
            "NewLifeMod": ("+20 to maximum Life",),
            "CurrentMod": ("+15 to maximum Mana",),
            "NewManaMod": ("+15 to maximum Mana",),
        }

        self.analyses = (analyze_unique_block(block, index, mod_texts),)

    def test_report_identifies_version_review(self) -> None:
        report = format_analysis_report(self.analyses)

        self.assertIn("Replacement candidates: 1", report)
        self.assertIn("Version review: 1", report)
        self.assertIn(
            "Version review line 13: SharedMod -> NewLifeMod",
            report,
        )

    def test_gui_excludes_version_review_from_batch(self) -> None:
        rows = build_result_rows(self.analyses)

        by_id = {
            row.existing_mod_id: row
            for row in rows
        }

        shared = by_id["SharedMod"]

        self.assertEqual(shared.status, "Version review")
        self.assertEqual(shared.proposed_mod_id, "NewLifeMod")
        self.assertFalse(shared.is_patchable)

        selected = collect_selected_replacements(
            rows,
            {row.key for row in rows},
        )

        self.assertEqual(selected, (by_id["CurrentMod"].match,))

if __name__ == "__main__":
    unittest.main()