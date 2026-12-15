from pathlib import Path
import unittest
import json
from tempfile import TemporaryDirectory
from unique_mod_id_patcher import workflow
from unique_mod_id_patcher.models import ModMatchStatus
from unique_mod_id_patcher.workflow import analyze_files


FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures"


class WorkflowTests(unittest.TestCase):
    def test_analyzes_three_input_files_together(self) -> None:
        analyses = analyze_files(
            dataset_path=FIXTURE_DIRECTORY / "minimal_uniques.json",
            mod_text_path=(
                FIXTURE_DIRECTORY
                / "minimal_mod_item_exclusive.lua"
            ),
            unique_lua_path=(
                FIXTURE_DIRECTORY
                / "analysis_unique_blocks.lua"
            ),
        )

        self.assertEqual(len(analyses), 1)

        analysis = analyses[0]
        self.assertEqual(
            analysis.block.name,
            "Abberath's Hooves",
        )
        self.assertEqual(len(analysis.unique_candidates), 1)
        self.assertEqual(len(analysis.mod_matches), 1)
        self.assertEqual(
            analysis.mod_matches[0].status,
            ModMatchStatus.ALREADY_CURRENT,
        )

    def test_analyzes_patch_files(self) -> None:
        current_path = FIXTURE_DIRECTORY / "minimal_uniques.json"
        matched_path = FIXTURE_DIRECTORY / "analysis_unique_blocks.lua"
        skipped_path = FIXTURE_DIRECTORY / "minimal_unique_blocks.lua"

        previous = json.loads(current_path.read_text(encoding="utf-8"))
        previous["leagueName"] = "Previous"
        previous["uniques"][0]["mods"][0]["modId"] = "OldMovementMod"

        with TemporaryDirectory() as folder:
            previous_path = Path(folder) / "previous.json"
            previous_path.write_text(json.dumps(previous), encoding="utf-8")

            result = workflow.analyze_patch_files(
                previous_path=previous_path,
                current_path=current_path,
                unique_lua_paths=(matched_path, skipped_path),
            )

        self.assertEqual(result.previous_league, "Previous")
        self.assertEqual(result.current_league, "Fixture")

        self.assertEqual(len(result.analysis.comparisons), 1)
        item, diff = result.analysis.comparisons[0]
        self.assertEqual(item.name, "Abberath's Hooves")
        self.assertEqual(diff.removed_ids, {"OldMovementMod"})
        self.assertEqual(diff.added_ids, {"MovementVelocityUnique__7"})

        self.assertEqual(
            [(entry.block.source_path, entry.block.start_line)
             for entry in result.analysis.skipped],
            [(skipped_path, 6), (skipped_path, 11)],
        )


if __name__ == "__main__":
    unittest.main()