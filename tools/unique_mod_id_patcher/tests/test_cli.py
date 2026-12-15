from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import unittest
import json

from unique_mod_id_patcher.cli import main
from tempfile import TemporaryDirectory

FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures"


class CliTests(unittest.TestCase):
    def test_prints_analysis_report(self) -> None:
        output = StringIO()

        with redirect_stdout(output):
            exit_code = main(
                [
                    "--dataset",
                    str(FIXTURE_DIRECTORY / "minimal_uniques.json"),
                    "--mod-text",
                    str(
                        FIXTURE_DIRECTORY
                        / "minimal_mod_item_exclusive.lua"
                    ),
                    "--unique-lua",
                    str(
                        FIXTURE_DIRECTORY
                        / "analysis_unique_blocks.lua"
                    ),
                ]
            )

        self.assertEqual(exit_code, 0)
        self.assertIn("Blocks analyzed: 1", output.getvalue())
        self.assertIn(
            "Already-current mods: 1",
            output.getvalue(),
        )

    def test_write_option_applies_all_safe_replacements(self) -> None:
        source_fixture = (
            FIXTURE_DIRECTORY
            / "replacement_unique_blocks.lua"
        )

        with TemporaryDirectory() as temporary_directory:
            target_path = (
                Path(temporary_directory)
                / "replacement_unique_blocks.lua"
            )
            original_bytes = source_fixture.read_bytes()
            target_path.write_bytes(original_bytes)

            output = StringIO()

            with redirect_stdout(output):
                exit_code = main(
                    [
                        "--dataset",
                        str(
                            FIXTURE_DIRECTORY
                            / "minimal_uniques.json"
                        ),
                        "--mod-text",
                        str(
                            FIXTURE_DIRECTORY
                            / "replacement_mod_item_exclusive.lua"
                        ),
                        "--unique-lua",
                        str(target_path),
                        "--write",
                    ]
                )

            expected_bytes = original_bytes.replace(
                b"OldMovementMod",
                b"MovementVelocityUnique__7",
            )

            self.assertEqual(exit_code, 0)
            self.assertEqual(
                target_path.read_bytes(),
                expected_bytes,
            )
            self.assertIn(
                "Wrote 1 replacement",
                output.getvalue(),
            )

    def test_compare_reports_changes_and_skips_without_writing(self) -> None:
        fixture = FIXTURE_DIRECTORY / "minimal_uniques.json"
        data = json.loads(fixture.read_text(encoding="utf-8"))
        data["leagueName"] = "Previous"
        data["uniques"][0]["mods"][0]["modId"] = "OldMovementMod"

        with TemporaryDirectory() as folder:
            root = Path(folder)
            current = root / "current.json"
            current.write_bytes(fixture.read_bytes())
            previous = root / "previous.json"
            previous.write_text(json.dumps(data), encoding="utf-8")

            for name in ("analysis_unique_blocks.lua", "minimal_unique_blocks.lua"):
                (root / name).write_bytes((FIXTURE_DIRECTORY / name).read_bytes())

            before = {p.name: p.read_bytes() for p in root.iterdir()}
            output = StringIO()

            with redirect_stdout(output):
                exit_code = main([
                    "compare",
                    "--previous", str(previous),
                    "--current", str(current),
                    "--unique-dir", str(root),
                ])

            self.assertEqual(exit_code, 0)
            self.assertEqual(before, {p.name: p.read_bytes() for p in root.iterdir()})

        report = output.getvalue()
        self.assertIn("Previous -> Fixture", report)
        self.assertIn("Items compared: 1", report)
        self.assertIn("Skipped items: 2", report)
        self.assertIn("First Boots (minimal_unique_blocks.lua, line 6)", report)
        self.assertIn("Removed: OldMovementMod", report)
        self.assertIn("Added: MovementVelocityUnique__7", report)

    def test_compare_rejects_write(self) -> None:
        dataset = str(FIXTURE_DIRECTORY / "minimal_uniques.json")
        errors = StringIO()

        with redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
            main([
                "compare",
                "--previous", dataset,
                "--current", dataset,
                "--unique-dir", str(FIXTURE_DIRECTORY),
                "--write",
            ])

        self.assertEqual(raised.exception.code, 2)
        self.assertIn("unrecognized arguments: --write", errors.getvalue())


if __name__ == "__main__":
    unittest.main()