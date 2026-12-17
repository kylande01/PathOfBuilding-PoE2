from pathlib import Path
import unittest

from unique_mod_id_patcher.json_loader import load_unique_dataset
from unique_mod_id_patcher.matcher import (
    analyze_unique_blocks,
    analyze_unique_block,
    classify_mod_match,
    find_mod_id_candidates,
    find_unique_candidates,
    index_uniques_by_identity,
    match_block_mods,
)

from unique_mod_id_patcher.models import (
    ModMatchStatus,
    ModOccurrence,
    UniqueBlock,
    UniqueDataset,
    UniqueItem,
    UniqueMod,
)
from unique_mod_id_patcher.unique_lua_loader import load_unique_blocks


FIXTURE_PATH = (
    Path(__file__).parent / "fixtures" / "minimal_uniques.json"
)
VARIANT_FIXTURE_PATH = (
    Path(__file__).parent
    / "fixtures"
    / "unique_blocks_with_variants.lua"
)

class MatcherTests(unittest.TestCase):
    def test_indexes_uniques_by_name_and_base_type(self) -> None:
        dataset = load_unique_dataset(FIXTURE_PATH)

        index = index_uniques_by_identity(dataset)

        identity = ("Abberath's Hooves", "Goathide Boots")

        self.assertIn(identity, index)
        self.assertEqual(
            index[identity],
            (dataset.uniques[0],),
        )

    def test_finds_candidate_using_current_base_type(self) -> None:
        historical_unique = UniqueItem(
            name="Variant Boots",
            base_type="Iron Greaves",
            vestigial_observed=False,
            mods=(),
        )
        current_unique = UniqueItem(
            name="Variant Boots",
            base_type="Titan Greaves",
            vestigial_observed=False,
            mods=(),
        )
        unrelated_unique = UniqueItem(
            name="Other Boots",
            base_type="Titan Greaves",
            vestigial_observed=False,
            mods=(),
        )
        dataset = UniqueDataset(
            league_name="Fixture",
            uniques=(
                historical_unique,
                current_unique,
                unrelated_unique,
            ),
        )

        block = load_unique_blocks(VARIANT_FIXTURE_PATH)[0]
        unique_index = index_uniques_by_identity(dataset)

        candidates = find_unique_candidates(
            block,
            unique_index,
        )

        self.assertEqual(candidates, (current_unique,))

    def test_finds_mod_id_candidate_with_identical_stat_text(self) -> None:
        occurrence = ModOccurrence(
            line_number=10,
            raw_line="OldMod",
            mod_id="OldMod",
            id_start_index=0,
            id_end_index=6,
            variant_numbers=(),
        )
        unique = UniqueItem(
            name="Example Boots",
            base_type="Iron Greaves",
            vestigial_observed=False,
            mods=(
                UniqueMod(
                    mod_group="explicit",
                    mod_id="NewMod",
                    stats=(),
                ),
                UniqueMod(
                    mod_group="explicit",
                    mod_id="DifferentMod",
                    stats=(),
                ),
            ),
        )
        mod_texts = {
            "OldMod": ("15% increased Movement Speed",),
            "NewMod": ("15% increased Movement Speed",),
            "DifferentMod": ("+20 to maximum Life",),
        }

        candidates = find_mod_id_candidates(
            occurrence,
            unique,
            mod_texts,
        )

        self.assertEqual(candidates, ("NewMod",))

    def test_classifies_one_different_candidate_as_replacement(self) -> None:
        occurrence = ModOccurrence(
            line_number=10,
            raw_line="OldMod",
            mod_id="OldMod",
            id_start_index=0,
            id_end_index=6,
            variant_numbers=(),
        )

        match = classify_mod_match(
            occurrence,
            candidate_ids=("NewMod",),
        )

        self.assertEqual(match.occurrence, occurrence)
        self.assertEqual(match.status, ModMatchStatus.REPLACEMENT)
        self.assertEqual(match.candidate_ids, ("NewMod",))

    def test_classifies_authoritative_existing_id_as_current(self) -> None:
        occurrence = ModOccurrence(
            line_number=10,
            raw_line="OldMod",
            mod_id="OldMod",
            id_start_index=0,
            id_end_index=6,
            variant_numbers=(),
        )

        match = classify_mod_match(
            occurrence,
            candidate_ids=("OldMod",),
        )

        self.assertEqual(match.status, ModMatchStatus.ALREADY_CURRENT)
        self.assertEqual(match.candidate_ids, ("OldMod",))

    def test_classifies_no_candidates_as_unresolved(self) -> None:
        occurrence = ModOccurrence(
            line_number=10,
            raw_line="OldMod",
            mod_id="OldMod",
            id_start_index=0,
            id_end_index=6,
            variant_numbers=(),
        )

        match = classify_mod_match(
            occurrence,
            candidate_ids=(),
        )

        self.assertEqual(match.status, ModMatchStatus.UNRESOLVED)
        self.assertEqual(match.candidate_ids, ())

    def test_classifies_multiple_candidates_as_ambiguous(self) -> None:
        occurrence = ModOccurrence(
            line_number=10,
            raw_line="OldMod",
            mod_id="OldMod",
            id_start_index=0,
            id_end_index=6,
            variant_numbers=(),
        )

        match = classify_mod_match(
            occurrence,
            candidate_ids=("NewMod", "OtherMod"),
        )

        self.assertEqual(match.status, ModMatchStatus.AMBIGUOUS)
        self.assertEqual(
            match.candidate_ids,
            ("NewMod", "OtherMod"),
        )

    def test_matches_only_mods_that_apply_to_current_variant(self) -> None:
        block = load_unique_blocks(VARIANT_FIXTURE_PATH)[0]

        unique = UniqueItem(
            name="Variant Boots",
            base_type="Titan Greaves",
            vestigial_observed=False,
            mods=(
                UniqueMod(
                    mod_group="explicit",
                    mod_id="NewOldMod",
                    stats=(),
                ),
                UniqueMod(
                    mod_group="explicit",
                    mod_id="CurrentMod",
                    stats=(),
                ),
                UniqueMod(
                    mod_group="explicit",
                    mod_id="NewSharedMod",
                    stats=(),
                ),
            ),
        )
        mod_texts = {
            "OldMod": ("Old text",),
            "NewOldMod": ("Old text",),
            "CurrentMod": ("Current text",),
            "SharedMod": ("Shared text",),
            "NewSharedMod": ("Shared text",),
        }

        matches = match_block_mods(
            block,
            unique,
            mod_texts,
        )

        self.assertEqual(
            tuple(match.occurrence.mod_id for match in matches),
            ("CurrentMod", "SharedMod"),
        )
        self.assertEqual(
            tuple(match.status for match in matches),
            (
                ModMatchStatus.ALREADY_CURRENT,
                ModMatchStatus.REQUIRES_VERSION_REVIEW,
            ),
        )
        self.assertEqual(
            matches[1].candidate_ids,
            ("NewSharedMod",),
        )

    def test_shared_legacy_variant_requires_review(self) -> None:
        block = UniqueBlock(
            name="Example Amulet",
            start_line=1,
            variants=("Pre 0.2.0", "Pre 0.4.0", "Current"),
            lines=(
                "{variant:1}OldMod",
                "{variant:2,3}OldMod",
                "{variant:3}OldMod",
            ),
        )

        unique = UniqueItem(
            name=block.name,
            base_type="Bloodstone Amulet",
            vestigial_observed=False,
            mods=(UniqueMod("explicit", "NewMod", ()),),
        )

        mod_texts = {
            "OldMod": ("Example text",),
            "NewMod": ("Example text",),
        }

        matches = match_block_mods(block, unique, mod_texts)

        self.assertEqual(
            [(m.occurrence.line_number, m.status) for m in matches],
            [
                (2, ModMatchStatus.REQUIRES_VERSION_REVIEW),
                (3, ModMatchStatus.REPLACEMENT),
            ],
        )

    def test_variant_target_already_in_use(self) -> None:
        block = UniqueBlock(
            name="Example Buckler",
            start_line=1,
            variants=("Choice A", "Choice B"),
            lines=(
                "{variant:1}KeptMod",
                "{variant:2}OldMod",
            ),
        )

        unique = UniqueItem(
            name=block.name,
            base_type="Array Buckler",
            vestigial_observed=False,
            mods=(UniqueMod("explicit", "KeptMod", ()),),
        )

        mod_texts = {
            "KeptMod": ("Example text",),
            "OldMod": ("Example text",),
        }

        kept, proposed = match_block_mods(block, unique, mod_texts)

        self.assertEqual(kept.status, ModMatchStatus.ALREADY_CURRENT)
        self.assertEqual(proposed.candidate_ids, ("KeptMod",))
        self.assertEqual(proposed.status, ModMatchStatus.TARGET_IN_USE)

    def test_mixed_variant_sharing(self) -> None:
        unique = UniqueItem(
            name="Example Helmet",
            base_type="Tribal Mask",
            vestigial_observed=False,
            mods=(UniqueMod("explicit", "NewMod", ()),),
        )

        mod_texts = {
            "OldMod": ("Example text",),
            "NewMod": ("Example text",),
        }

        for historical in ("Pre 0.4.0", "0.4.0"):
            with self.subTest(historical=historical):
                block = UniqueBlock(
                    name=unique.name,
                    start_line=1,
                    variants=(historical, "Equipment", "Skill Gems"),
                    lines=(
                        "{variant:2,3}OldMod",
                        "{variant:1,2}OldMod",
                        "OldMod",
                    ),
                )

                matches = match_block_mods(block, unique, mod_texts)

                self.assertEqual(
                    [(m.occurrence.line_number, m.status) for m in matches],
                    [
                        (1, ModMatchStatus.REPLACEMENT),
                        (2, ModMatchStatus.REQUIRES_VERSION_REVIEW),
                        (3, ModMatchStatus.REQUIRES_VERSION_REVIEW),
                    ],
                )

    def test_shared_version_mods_require_review(self) -> None:
        path = FIXTURE_PATH.parent / "unique_blocks_with_versions.lua"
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

        mod_texts = {
            "SharedMod": ("+20 to maximum Life",),
            "NewLifeMod": ("+20 to maximum Life",),
            "UntaggedMod": ("+15 to maximum Mana",),
            "NewManaMod": ("+15 to maximum Mana",),
        }

        matches = match_block_mods(block, unique, mod_texts)

        self.assertEqual(len(matches), 2)

        for match in matches:
            with self.subTest(mod_id=match.occurrence.mod_id):
                self.assertEqual(len(match.candidate_ids), 1)
                self.assertEqual(
                    match.status,
                    ModMatchStatus.REQUIRES_VERSION_REVIEW,
                )

    def test_does_not_match_mods_for_ambiguous_unique_identity(self) -> None:
        block = load_unique_blocks(VARIANT_FIXTURE_PATH)[0]

        first_candidate = UniqueItem(
            name="Variant Boots",
            base_type="Titan Greaves",
            vestigial_observed=False,
            mods=(),
        )
        second_candidate = UniqueItem(
            name="Variant Boots",
            base_type="Titan Greaves",
            vestigial_observed=True,
            mods=(),
        )
        dataset = UniqueDataset(
            league_name="Fixture",
            uniques=(
                first_candidate,
                second_candidate,
            ),
        )
        unique_index = index_uniques_by_identity(dataset)

        analysis = analyze_unique_block(
            block,
            unique_index,
            mod_texts={
                "CurrentMod": ("Current text",),
            },
        )

        self.assertEqual(
            analysis.unique_candidates,
            (first_candidate, second_candidate),
        )
        self.assertEqual(analysis.mod_matches, ())

    def test_analyzes_every_unique_block_in_a_file(self) -> None:
        blocks = load_unique_blocks(FIXTURE_PATH.parent / "minimal_unique_blocks.lua")

        first_unique = UniqueItem(
            name="First Boots",
            base_type="Iron Greaves",
            vestigial_observed=False,
            mods=(
                UniqueMod(
                    mod_group="explicit",
                    mod_id="FirstMod",
                    stats=(),
                ),
            ),
        )
        dataset = UniqueDataset(
            league_name="Fixture",
            uniques=(first_unique,),
        )
        unique_index = index_uniques_by_identity(dataset)
        mod_texts = {
            "FirstMod": ("First text",),
            "SecondMod": ("Second text",),
        }

        analyses = analyze_unique_blocks(
            blocks,
            unique_index,
            mod_texts,
        )

        self.assertEqual(len(analyses), 2)

        self.assertEqual(
            analyses[0].unique_candidates,
            (first_unique,),
        )
        self.assertEqual(
            analyses[0].mod_matches[0].status,
            ModMatchStatus.ALREADY_CURRENT,
        )

        self.assertEqual(analyses[1].unique_candidates, ())
        self.assertEqual(analyses[1].mod_matches, ())

    def test_group_eligibility_keeps_matching_targets(self) -> None:
        block = UniqueBlock(
            name="Example Boots",
            start_line=1,
            lines=(
                "Example Boots",
                "Iron Greaves",
                "Implicits: 1",
                "OldImplicit",
                "OldExplicit",
            ),
            variants=(),
        )

        item = UniqueItem(
            block.name, "Iron Greaves", False,
            (
                UniqueMod("explicit", "NewExplicit", ()),
                UniqueMod("implicit", "NewImplicit", ()),
            ),
        )

        text = ("15% increased Movement Speed",)

        texts = {
            "OldImplicit": text,
            "OldExplicit": text,
            "NewImplicit": text,
            "NewExplicit": text,
        }

        matches = match_block_mods(block, item, texts)

        self.assertEqual(
            [(m.occurrence.mod_id, m.candidate_ids) for m in matches],
            [
                ("OldImplicit", ("NewImplicit",)),
                ("OldExplicit", ("NewExplicit",)),
            ],
        )

    def test_group_eligibility_rejects_wrong_group(self) -> None:
        block = UniqueBlock(
            "Example Boots", 1,
            ("Example Boots", "Iron Greaves", "OldMod"),
            (),
        )

        item = UniqueItem(
            block.name, "Iron Greaves", False,
            (UniqueMod("implicit", "NewMod", ()),),
        )

        text = ("15% increased Movement Speed",)

        matches = match_block_mods(
            block,
            item,
            {"OldMod": text, "NewMod": text},
        )

        self.assertEqual(len(matches), 1)
        self.assertEqual(
            matches[0].status,
            ModMatchStatus.UNRESOLVED,
        )
        self.assertEqual(matches[0].candidate_ids, ())

    def test_inherited_implicit_goregirdle(self) -> None:
        mod_id = "BeltImplicitPhysicalDamageReductionRating1"
        armour = "+(140-180) to Armour"

        block = UniqueBlock(
            name="Goregirdle",
            start_line=74,
            lines=(
                "Goregirdle",
                "Plate Belt",
                "League: Dawn of the Hunt",
                "Variant: Pre 0.5.0",
                "Variant: Current",
                "{variant:2}" + mod_id,
                "{variant:1}" + mod_id + "[100,140]",
            ),
            variants=("Pre 0.5.0", "Current"),
        )

        item = UniqueItem(
            block.name, "Plate Belt", False,
            (UniqueMod("implicit", mod_id, ()),),
        )

        matches = match_block_mods(
            block,
            item,
            {mod_id: (armour,)},
            base_implicit_lines=(armour, "Has (1-3) Charm Slot"),
        )

        self.assertEqual(len(matches), 1)
        match = matches[0]

        self.assertEqual(match.status, ModMatchStatus.ALREADY_CURRENT)
        self.assertEqual(match.occurrence.mod_group, "implicit")
        self.assertEqual(match.occurrence.line_number, 79)
        self.assertEqual(
            match.occurrence.raw_line,
            "{variant:2}" + mod_id,
        )

    def test_inherited_implicit_without_base_evidence(self) -> None:
        block = UniqueBlock(
            name="Example Belt",
            start_line=1,
            lines=(
                "Example Belt",
                "Plate Belt",
                "Version: Current",
                "{version:1}ArmourMod",
            ),
            versions=("Current",),
            variants=(),
        )

        item = UniqueItem(
            block.name, "Plate Belt", False,
            (
                UniqueMod("implicit", "ArmourMod", ()),
                UniqueMod("explicit", "OtherMod", ()),
            ),
        )

        text = ("+(140-180) to Armour",)

        texts = {
            "ArmourMod": text,
            "OtherMod": text,
        }

        matches = match_block_mods(block, item, texts)

        self.assertEqual(len(matches), 1)
        self.assertEqual(
            matches[0].status,
            ModMatchStatus.UNRESOLVED,
        )
        self.assertEqual(matches[0].candidate_ids, ())

    def test_missing_text_recognizes_current_id(self) -> None:
        skill_id = "UniqueMistRavenCompanionSkill1"

        block = UniqueBlock(
            name="The Auspex",
            start_line=1,
            lines=("The Auspex", "Exquisite Vest", skill_id),
            variants=(),
        )

        item = UniqueItem(
            block.name, "Exquisite Vest", False,
            (UniqueMod("explicit", skill_id, ()),),
        )

        matches = match_block_mods(block, item, mod_texts={})

        self.assertEqual(len(matches), 1)
        match = matches[0]

        self.assertEqual(match.occurrence.mod_id, skill_id)
        self.assertEqual(match.status, ModMatchStatus.ALREADY_CURRENT)
        self.assertEqual(match.candidate_ids, (skill_id,))

    def test_missing_text_cannot_justify_replacement(self) -> None:
        block = UniqueBlock(
            name="Example Vest",
            start_line=1,
            lines=("Example Vest", "Exquisite Vest", "OldSkill"),
            variants=(),
        )

        item = UniqueItem(
            block.name, "Exquisite Vest", False,
            (UniqueMod("explicit", "NewSkill", ()),),
        )

        texts = {
            "OldSkill": (),
            "NewSkill": (),
        }

        matches = match_block_mods(block, item, texts)

        self.assertEqual(len(matches), 1)
        self.assertEqual(
            matches[0].status,
            ModMatchStatus.UNRESOLVED,
        )
        self.assertEqual(matches[0].candidate_ids, ())

    def test_granted_skill_confirms_desecrated_id(self) -> None:
        skill_id = "UniqueKulemakHisScatteringCalamity_1"

        block = UniqueBlock(
            name="The Unborn Lich",
            start_line=1,
            lines=(
                "The Unborn Lich",
                "Ravenous Staff",
                "Variant: His Scattering Calamity",
                "{variant:1}" + skill_id,
            ),
            variants=("His Scattering Calamity",),
        )

        item = UniqueItem(
            block.name, "Ravenous Staff", False,
            (UniqueMod("desecrated", skill_id, ()),),
        )

        matches = match_block_mods(
            block,
            item,
            mod_texts={},
            granted_skill_ids=frozenset({skill_id}),
        )

        self.assertEqual(len(matches), 1)
        match = matches[0]

        self.assertEqual(match.status, ModMatchStatus.ALREADY_CURRENT)
        self.assertEqual(match.occurrence.mod_group, "desecrated")
        self.assertEqual(match.occurrence.variant_numbers, (1,))
        self.assertEqual(match.candidate_ids, (skill_id,))

    def test_granted_skill_missing_from_json_stays_unresolved(self) -> None:
        skill_id = "UniqueKulemakHisDarkHorizon_1"

        block = UniqueBlock(
            name="The Unborn Lich",
            start_line=1,
            lines=(
                "The Unborn Lich",
                "Ravenous Staff",
                "Variant: His Dark Horizon",
                "{variant:1}" + skill_id,
            ),
            variants=("His Dark Horizon",),
        )

        item = UniqueItem(
            block.name, "Ravenous Staff", False, ()
        )

        matches = match_block_mods(
            block,
            item,
            mod_texts={},
            granted_skill_ids=frozenset({skill_id}),
        )

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].occurrence.mod_id, skill_id)
        self.assertEqual(
            matches[0].status,
            ModMatchStatus.UNRESOLVED,
        )
        self.assertEqual(matches[0].candidate_ids, ())


if __name__ == "__main__":
    unittest.main()