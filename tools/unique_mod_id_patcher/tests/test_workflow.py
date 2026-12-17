from pathlib import Path
import unittest
import json
import struct
from tempfile import TemporaryDirectory
from unique_mod_id_patcher import workflow
from unique_mod_id_patcher.models import (
    ImplicitVerdict,
    ModMatchStatus,
    ModStat,
)
from unique_mod_id_patcher.workflow import analyze_files
from unittest.mock import patch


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

    def test_discovers_base_implicits(self) -> None:
        fixture = FIXTURE_DIRECTORY / "minimal_uniques.json"
        data = json.loads(fixture.read_text(encoding="utf-8"))

        item = data["uniques"][0]
        item["name"] = "Goregirdle"
        item["baseType"] = "Plate Belt"

        mod_id = "BeltImplicitPhysicalDamageReductionRating1"

        item["mods"] = [
            {"modGroup": "implicit", "modId": mod_id, "stats": []}
        ]

        with TemporaryDirectory() as folder:
            root = Path(folder)
            dataset = root / "uniques.json"
            dataset.write_text(json.dumps(data), encoding="utf-8")

            data_dir = root / "Data"
            data_dir.mkdir()

            resolver = data_dir / "ModItemExclusive.lua"
            resolver.write_text(
                f'["{mod_id}"] = {{ affix = "", "+(140-180) to Armour", '
                'statOrder = { 1 }, level = 1 },\n',
                encoding="utf-8",
            )

            source = root / "belt.lua"
            source.write_text(
                "return {\n[[\nGoregirdle\nPlate Belt\nVariant: Current\n"
                "{variant:1}" + mod_id + "\n]],\n}\n",
                encoding="utf-8",
            )

            cases = (
                (None, ModMatchStatus.UNRESOLVED),
                ("Other Belt", ModMatchStatus.UNRESOLVED),
                ("Plate Belt", ModMatchStatus.ALREADY_CURRENT),
            )

            for base_name, expected in cases:
                with self.subTest(base=base_name):
                    if base_name is not None:
                        bases = data_dir / "Bases"
                        bases.mkdir(exist_ok=True)

                        (bases / "belt.lua").write_text(
                            'itemBases["Example"] = {\n'
                            f'    name = "{base_name}",\n'
                            '    implicit = "+(140-180) to Armour",\n'
                            '}\n',
                            encoding="utf-8",
                        )

                    analysis, = analyze_files(dataset, resolver, source)
                    match, = analysis.mod_matches

                    self.assertEqual(match.status, expected)

                    if expected is ModMatchStatus.ALREADY_CURRENT:
                        self.assertEqual(
                            match.occurrence.mod_group,
                            "implicit",
                        )

    def test_desecrated_group_requires_matching_evidence(self) -> None:
        mod_id = "UniqueKulemakSpiritAndSpiritReservationEfficiency_1"

        fixture = FIXTURE_DIRECTORY / "minimal_uniques.json"
        data = json.loads(fixture.read_text(encoding="utf-8"))

        item = data["uniques"][0]
        item["name"] = "The Unborn Lich"
        item["baseType"] = "Ravenous Staff"

        cases = (
            ("desecrated", "unveiled_mod", ModMatchStatus.ALREADY_CURRENT),
            ("explicit", "unveiled_mod", ModMatchStatus.UNRESOLVED),
            ("desecrated", "spirit", ModMatchStatus.UNRESOLVED),
        )

        with TemporaryDirectory() as folder:
            root = Path(folder)
            dataset = root / "uniques.json"
            primary = root / "ModItemExclusive.lua"
            veiled = root / "ModVeiled.lua"
            source = root / "staff.lua"

            primary.write_bytes(
                (FIXTURE_DIRECTORY / "minimal_mod_item_exclusive.lua").read_bytes()
            )

            source.write_text(
                "return {\n[[\nThe Unborn Lich\nRavenous Staff\n"
                "Variant: Spirit and Spirit Reservation Efficiency\n"
                "{variant:1}" + mod_id + "\n]],\n}\n",
                encoding="utf-8",
            )

            for group, tag, expected in cases:
                with self.subTest(group=group, tag=tag):
                    item["mods"] = [
                        {"modGroup": group, "modId": mod_id, "stats": []}
                    ]

                    dataset.write_text(
                        json.dumps(data),
                        encoding="utf-8",
                    )

                    veiled.write_text(
                        f'["{mod_id}"] = {{ affix = "", "+(40-60) to Spirit", '
                        'statOrder = { 1 }, '
                        f'modTags = {{ "{tag}" }}, }},\n',
                        encoding="utf-8",
                    )

                    analysis, = analyze_files(dataset, primary, source)
                    match, = analysis.mod_matches

                    self.assertEqual(match.status, expected)

                    if expected is ModMatchStatus.ALREADY_CURRENT:
                        self.assertEqual(
                            match.occurrence.mod_group,
                            "desecrated",
                        )
                        self.assertEqual(match.candidate_ids, (mod_id,))
                    else:
                        self.assertEqual(match.candidate_ids, ())

    def test_discovers_granted_skill_ids(self) -> None:
        mod_id = "UniqueKulemakHisScatteringCalamity_1"

        fixture = FIXTURE_DIRECTORY / "minimal_uniques.json"
        data = json.loads(fixture.read_text(encoding="utf-8"))

        item = data["uniques"][0]
        item["name"] = "The Unborn Lich"
        item["baseType"] = "Ravenous Staff"

        mod = {
            "modGroup": "desecrated",
            "modId": mod_id,
            "stats": [],
        }

        marker = b"\xBB" * 8

        mods = (
            struct.pack("<IQ", 1, len(marker))
            + marker
            + mod_id.encode("utf-16-le")
            + bytes(4)
        )

        grants = struct.pack("<IQQQQ", 1, 0, 0, 12, 0) + marker

        cases = (
            (False, True, ModMatchStatus.UNRESOLVED),
            (True, True, ModMatchStatus.ALREADY_CURRENT),
            (True, False, ModMatchStatus.UNRESOLVED),
        )

        for exported, in_json, expected in cases:
            with (
                self.subTest(exported=exported, in_json=in_json),
                TemporaryDirectory() as folder,
            ):
                root = Path(folder)

                dataset = root / "uniques.json"
                item["mods"] = [mod] if in_json else []
                dataset.write_text(json.dumps(data), encoding="utf-8")

                primary = root / "Data" / "ModItemExclusive.lua"
                primary.parent.mkdir()

                primary.write_bytes(
                    (FIXTURE_DIRECTORY / "minimal_mod_item_exclusive.lua").read_bytes()
                )

                source = root / "staff.lua"

                source.write_text(
                    "return {\n[[\nThe Unborn Lich\nRavenous Staff\n"
                    "Variant: His Scattering Calamity\n"
                    "{variant:1}" + mod_id + "\n]],\n}\n",
                    encoding="utf-8",
                )

                if exported:
                    balance = root / "Export" / "ggpk" / "data" / "balance"
                    balance.mkdir(parents=True)

                    (balance / "mods.datc64").write_bytes(mods)
                    (balance / "modgrantedskills.datc64").write_bytes(grants)

                analysis, = analyze_files(dataset, primary, source)

                self.assertEqual(len(analysis.mod_matches), 1)

                match, = analysis.mod_matches

                self.assertEqual(match.occurrence.mod_id, mod_id)
                self.assertEqual(match.status, expected)

                if expected is ModMatchStatus.ALREADY_CURRENT:
                    self.assertEqual(
                        match.occurrence.mod_group,
                        "desecrated",
                    )
                    self.assertEqual(match.candidate_ids, (mod_id,))
                else:
                    self.assertEqual(match.candidate_ids, ())

    def test_discovers_binary_only_mod_id(self) -> None:
        mod_id = "UniqueCriticalsCannotConsumeImpale1"

        fixture = FIXTURE_DIRECTORY / "minimal_uniques.json"
        data = json.loads(fixture.read_text(encoding="utf-8"))

        item = data["uniques"][0]
        item["name"] = "Dreadfist"
        item["baseType"] = "Bolstered Mitts"
        item["mods"] = []

        with TemporaryDirectory() as folder:
            root = Path(folder)

            dataset = root / "uniques.json"
            dataset.write_text(json.dumps(data), encoding="utf-8")

            primary = root / "Data" / "ModItemExclusive.lua"
            primary.parent.mkdir()

            primary.write_bytes(
                (FIXTURE_DIRECTORY / "minimal_mod_item_exclusive.lua").read_bytes()
            )

            source = root / "gloves.lua"

            source.write_text(
                "return {\n[[\nDreadfist\nBolstered Mitts\n"
                "UnknownFixtureLine\n" + mod_id + "\n]],\n}\n",
                encoding="utf-8",
            )

            before, = analyze_files(dataset, primary, source)
            self.assertEqual(before.mod_matches, ())

            balance = root / "Export" / "ggpk" / "data" / "balance"
            balance.mkdir(parents=True)

            marker = b"\xBB" * 8

            (balance / "mods.datc64").write_bytes(
                struct.pack("<IQ", 1, len(marker))
                + marker
                + mod_id.encode("utf-16-le")
                + bytes(4)
            )

            analysis, = analyze_files(dataset, primary, source)

        self.assertEqual(len(analysis.mod_matches), 1)

        match, = analysis.mod_matches

        self.assertEqual(match.occurrence.mod_id, mod_id)
        self.assertEqual(match.status, ModMatchStatus.UNRESOLVED)
        self.assertEqual(match.candidate_ids, ())

    def test_patch_workflow_reviews_replacements(self) -> None:
        current = FIXTURE_DIRECTORY / "minimal_uniques.json"
        catalog = FIXTURE_DIRECTORY / "replacement_mod_item_exclusive.lua"

        original = (
            FIXTURE_DIRECTORY / "replacement_unique_blocks.lua"
        ).read_bytes()

        target = "MovementVelocityUnique__7"

        cases = (
            (target, 15, ModMatchStatus.REPLACEMENT),
            ("OldMovementMod", 15, ModMatchStatus.REQUIRES_VERSION_REVIEW),
            (target, 10, ModMatchStatus.REQUIRES_VERSION_REVIEW),
        )

        with TemporaryDirectory() as folder:
            previous = Path(folder) / "previous.json"
            source = Path(folder) / "boots.lua"
            source.write_bytes(original)

            for old_id, speed, expected in cases:
                with self.subTest(old_id=old_id, speed=speed):
                    data = json.loads(
                        current.read_text(encoding="utf-8")
                    )

                    mod = data["uniques"][0]["mods"][0]
                    mod["modId"] = old_id
                    mod["stats"][0].update(min=speed, max=speed)

                    previous.write_text(
                        json.dumps(data),
                        encoding="utf-8",
                    )

                    result = workflow.analyze_patch_files(
                        previous_path=previous,
                        current_path=current,
                        unique_lua_paths=(source,),
                        mod_text_path=catalog,
                    )

                    reviewed, = result.reviewed_blocks
                    match, = reviewed.mod_matches

                    self.assertEqual(match.status, expected)
                    self.assertEqual(match.candidate_ids, (target,))
                    self.assertEqual(source.read_bytes(), original)

    def test_patch_implicit_verdict(self) -> None:
        fixture = FIXTURE_DIRECTORY / "minimal_uniques.json"

        with TemporaryDirectory() as folder:
            root = Path(folder)
            bases = root / "Data" / "Bases"
            bases.mkdir(parents=True)

            (bases / "boots.lua").write_text(
                'itemBases["Boot"] = {\nname = "Goathide Boots",\n}\n',
                encoding="utf-8",
            )

            catalog = bases.parent / "ModItemExclusive.lua"
            catalog.write_bytes(
                (FIXTURE_DIRECTORY / "minimal_mod_item_exclusive.lua").read_bytes()
            )

            def verdict() -> ImplicitVerdict:
                result = workflow.analyze_patch_files(
                    previous_path=fixture,
                    current_path=fixture,
                    unique_lua_paths=(FIXTURE_DIRECTORY / "analysis_unique_blocks.lua",),
                    mod_text_path=catalog,
                )
                return result.analysis.exact_matches[0].implicit_id_verdict

            self.assertEqual(verdict(), ImplicitVerdict.UNKNOWN)

            balance = root / "Export" / "ggpk" / "data" / "balance"
            balance.mkdir(parents=True)
            marker = b"\xBB" * 8
            row = bytearray(365)

            struct.pack_into("<Q", row, 0, 24)
            struct.pack_into("<QQ", row, 68, 1, 8)

            (balance / "baseitemtypes.datc64").write_bytes(
                struct.pack("<I", 1) + row + marker + bytes(16)
                + "Boot".encode("utf-16-le") + bytes(4)
            )

            (balance / "mods.datc64").write_bytes(
                struct.pack("<IQ", 1, 8) + marker
                + "EmptyStatsFixture".encode("utf-16-le") + bytes(4)
            )

            self.assertEqual(verdict(), ImplicitVerdict.MATCH)

    def test_version_inputs_required_together(self) -> None:
        fixture = FIXTURE_DIRECTORY / "minimal_uniques.json"

        with self.assertRaises(ValueError):
            workflow.analyze_patch_files(
                previous_path=fixture,
                current_path=fixture,
                unique_lua_paths=(),
                patch="1.0.0",
            )

    def test_version_preview_from_catalogs(self) -> None:
        current = FIXTURE_DIRECTORY / "minimal_uniques.json"
        data = json.loads(current.read_text(encoding="utf-8"))
        mod = data["uniques"][0]["mods"][0]
        stat = mod["stats"][0]
        stat.update(min=10, max=10)

        with TemporaryDirectory() as folder:
            root = Path(folder)
            previous = root / "previous.json"
            previous.write_text(json.dumps(data), encoding="utf-8")

            catalogs = {
                root / "old": {mod["modId"]: (ModStat(stat["statId"], 10, 10),)},
                root / "new": {mod["modId"]: (ModStat(stat["statId"], 15, 15),)},
            }

            with patch.object(workflow, "load_mod_stats", side_effect=catalogs.__getitem__):
                result = workflow.analyze_patch_files(
                    previous_path=previous,
                    current_path=current,
                    unique_lua_paths=(FIXTURE_DIRECTORY / "analysis_unique_blocks.lua",),
                    patch="1.0.0",
                    previous_balance=root / "old",
                    current_balance=root / "new",
                )

        preview = result.analysis.exact_matches[0].version_preview or ()
        self.assertIn("Version: Pre 1.0.0", preview)
        self.assertIn("{version:1}MovementVelocityUnique__7[10,10]", preview)

if __name__ == "__main__":
    unittest.main()