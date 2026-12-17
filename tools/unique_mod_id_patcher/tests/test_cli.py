from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import unittest
import json

from unique_mod_id_patcher.cli import main
from tempfile import TemporaryDirectory
from unittest.mock import patch
from unique_mod_id_patcher import workflow
from unique_mod_id_patcher.models import ModStat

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

    def test_compare_reports_base_migrations(self) -> None:
        fixture = FIXTURE_DIRECTORY / "minimal_uniques.json"
        source = FIXTURE_DIRECTORY / "analysis_unique_blocks.lua"

        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "boots.lua").write_bytes(source.read_bytes())
            previous = root / "previous.json"

            for change_id in (False, True):
                with self.subTest(change_id=change_id):
                    data = json.loads(fixture.read_text(encoding="utf-8"))
                    data["leagueName"] = "Previous"
                    item = data["uniques"][0]
                    item["baseType"] = "Old Boots"
                    if change_id:
                        item["mods"][0]["modId"] = "OldMovementMod"

                    previous.write_text(json.dumps(data), encoding="utf-8")
                    output = StringIO()
                    with redirect_stdout(output):
                        exit_code = main([
                            "compare",
                            "--previous", str(previous),
                            "--current", str(fixture),
                            "--unique-dir", str(root),
                        ])

                    self.assertEqual(exit_code, 0)
                    text = output.getvalue()
                    lines = text.splitlines()
                    self.assertIn("Items compared: 1", lines)
                    self.assertIn("Items changed: 1", lines)
                    self.assertIn("Items unchanged: 0", lines)
                    self.assertIn("Base migrations requiring review: 1", lines)
                    self.assertEqual(text.count("Abberath's Hooves"), 1)
                    self.assertIn("Abberath's Hooves (boots.lua, line 3)", lines)
                    self.assertIn("Base: Old Boots -> Goathide Boots", lines)

                    if change_id:
                        self.assertIn("Total modifier changes: 2", lines)
                        self.assertIn("Removed: OldMovementMod", lines)
                        self.assertIn("Added: MovementVelocityUnique__7", lines)
                    else:
                        self.assertIn("Total modifier changes: 0", lines)
                        self.assertIn("No explicit modifier changes.", lines)

    def test_compare_group_totals(self) -> None:
        fixture = FIXTURE_DIRECTORY / "minimal_uniques.json"
        source = FIXTURE_DIRECTORY / "analysis_unique_blocks.lua"

        cases = (
            ("implicit only", False, False),
            ("both groups", True, False),
            ("base migration", False, True),
        )

        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "boots.lua").write_bytes(source.read_bytes())
            previous = root / "previous.json"

            for label, change_range, migrate in cases:
                with self.subTest(case=label):
                    data = json.loads(fixture.read_text(encoding="utf-8"))
                    item = data["uniques"][0]
                    explicit, implicit = item["mods"]
                    implicit["modId"] = "OldImplicit"

                    if change_range:
                        explicit["stats"][0]["min"] = 10
                    if migrate:
                        item["baseType"] = "Old Boots"

                    previous.write_text(json.dumps(data), encoding="utf-8")
                    output = StringIO()

                    with redirect_stdout(output):
                        exit_code = main([
                            "compare",
                            "--previous", str(previous),
                            "--current", str(fixture),
                            "--unique-dir", str(root),
                        ])

                    lines = output.getvalue().splitlines()
                    explicit_count = 1 if change_range else 0

                    self.assertEqual(exit_code, 0)
                    self.assertIn("Items compared: 1", lines)
                    self.assertIn("Items changed: 1", lines)
                    self.assertIn("Items unchanged: 0", lines)
                    self.assertIn(
                        f"Explicit modifier changes: {explicit_count}",
                        lines,
                    )
                    self.assertIn("Implicit modifier changes: 2", lines)
                    self.assertIn(
                        f"Total modifier changes: {explicit_count + 2}",
                        lines,
                    )

    def test_compare_historical_review(self) -> None:
        current = FIXTURE_DIRECTORY / "minimal_uniques.json"
        catalog = FIXTURE_DIRECTORY / "replacement_mod_item_exclusive.lua"

        original = (
            FIXTURE_DIRECTORY / "replacement_unique_blocks.lua"
        ).read_bytes()

        target = "MovementVelocityUnique__7"

        cases = (
            (target, 1, 0, "Replacement"),
            ("OldMovementMod", 0, 1, "Version review"),
        )

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "boots.lua"
            source.write_bytes(original)
            previous = root / "previous.json"

            for old_id, replacements, reviews, label in cases:
                with self.subTest(old_id=old_id):
                    data = json.loads(
                        current.read_text(encoding="utf-8")
                    )

                    data["uniques"][0]["mods"][0]["modId"] = old_id

                    previous.write_text(
                        json.dumps(data),
                        encoding="utf-8",
                    )

                    output = StringIO()

                    with redirect_stdout(output):
                        exit_code = main([
                            "compare",
                            "--previous", str(previous),
                            "--current", str(current),
                            "--unique-dir", str(root),
                            "--mod-text", str(catalog),
                        ])

                    self.assertEqual(exit_code, 0)

                    lines = output.getvalue().splitlines()

                    self.assertIn("Items compared: 1", lines)
                    self.assertIn("Historical modifier review", lines)

                    self.assertIn(
                        f"Replacement candidates: {replacements}",
                        lines,
                    )
                    self.assertIn(
                        f"Version review: {reviews}",
                        lines,
                    )

                    self.assertIn(
                        "Abberath's Hooves (boots.lua, line 3)",
                        lines,
                    )

                    self.assertIn(
                        f"{label} line 5: OldMovementMod -> {target}",
                        lines,
                    )

                    self.assertEqual(source.read_bytes(), original)

    def test_compare_version_preview(self) -> None:
        current = FIXTURE_DIRECTORY / "minimal_uniques.json"
        data = json.loads(current.read_text(encoding="utf-8"))
        mod = data["uniques"][0]["mods"][0]
        stat = mod["stats"][0]
        stat.update(min=10, max=10)

        catalogs = [
            {mod["modId"]: (ModStat(stat["statId"], n, n),)}
            for n in (10, 15)
        ]

        with TemporaryDirectory() as folder:
            root = Path(folder)
            previous = root / "old.json"
            previous.write_text(json.dumps(data), encoding="utf-8")

            source = root / "boots.lua"
            original = (FIXTURE_DIRECTORY / "analysis_unique_blocks.lua").read_bytes()
            source.write_bytes(original)
            output = StringIO()

            with patch.object(workflow, "load_mod_stats", side_effect=catalogs), redirect_stdout(output):
                code = main([
                    "compare",
                    "--previous", str(previous),
                    "--current", str(current),
                    "--unique-dir", folder,
                    "--patch", "1.0.0",
                    "--previous-balance", "old",
                    "--current-balance", "new",
                ])

            self.assertEqual(code, 0)
            self.assertEqual(source.read_bytes(), original)
            self.assertIn("Version previews: 1", output.getvalue())
            self.assertIn("{version:1}MovementVelocityUnique__7[10,10]", output.getvalue())


if __name__ == "__main__":
    unittest.main()