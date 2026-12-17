from pathlib import Path
import unittest

from unique_mod_id_patcher.unique_lua_loader import (
    applies_to_current_variant,
    find_current_base_types,
    find_mod_occurrences,
    load_unique_blocks,
    parse_mod_line,
)

from unique_mod_id_patcher.models import UniqueBlock


FIXTURE_PATH = (
    Path(__file__).parent / "fixtures" / "minimal_unique_blocks.lua"
)
VARIANT_FIXTURE_PATH = (
    Path(__file__).parent / "fixtures" / "unique_blocks_with_variants.lua"
)
VERSION_FIXTURE_PATH = (
    Path(__file__).parent / "fixtures" / "unique_blocks_with_versions.lua"
)
NO_TRAILING_COMMA_FIXTURE_PATH = (
    Path(__file__).parent
    / "fixtures"
    / "final_block_without_trailing_comma.lua"
)
INLINE_TABLE_END_FIXTURE_PATH = (
    Path(__file__).parent
    / "fixtures"
    / "final_block_with_inline_table_end.lua"
)


class UniqueLuaLoaderTests(unittest.TestCase):
    def test_loads_unique_blocks_with_source_positions(self) -> None:
        blocks = load_unique_blocks(FIXTURE_PATH)

        self.assertEqual(len(blocks), 2)

        first = blocks[0]
        self.assertEqual(first.name, "First Boots")
        self.assertEqual(first.start_line, 6)
        self.assertEqual(
            first.lines,
            (
                "First Boots",
                "Iron Greaves",
                "Requires Level 1",
                "FirstMod",
            ),
        )

        second = blocks[1]
        self.assertEqual(second.name, "Second Boots")
        self.assertEqual(second.start_line, 11)
        self.assertEqual(
            second.lines,
            (
                "Second Boots",
                "Wool Shoes",
                "SecondMod",
            ),
        )

    def test_loads_final_block_without_trailing_comma(self) -> None:
        blocks = load_unique_blocks(NO_TRAILING_COMMA_FIXTURE_PATH)

        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].name, "Final Boots")
        self.assertEqual(
            blocks[0].lines,
            (
                "Final Boots",
                "Iron Greaves",
                "FinalMod",
            ),
        )

    def test_loads_final_block_with_inline_table_end(self) -> None:
        blocks = load_unique_blocks(INLINE_TABLE_END_FIXTURE_PATH)

        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].name, "Inline Boots")
        self.assertEqual(
            blocks[0].lines,
            (
                "Inline Boots",
                "Wool Shoes",
                "InlineMod",
            ),
        )

    def test_collects_variant_names_in_lua_order(self) -> None:
        blocks = load_unique_blocks(VARIANT_FIXTURE_PATH)

        self.assertEqual(len(blocks), 1)
        self.assertEqual(
            blocks[0].variants,
            (
                "Pre 3.20.0",
                "Current",
            ),
        )

    def test_collects_versions_and_variants_in_lua_order (self) -> None:
        blocks = load_unique_blocks(VERSION_FIXTURE_PATH)

        self.assertEqual(len(blocks), 1)

        block = blocks[0]

        self.assertEqual(
            block.variants,
            (
                "Small Ring",
                "Large Ring",
            ),
        )

        self.assertEqual(
            block.versions,
            (
                "Pre 0.4.0",
                "Pre 1.0.0",
                "Current",
            ),
        )

    def test_parses_version_numbers_separately_from_variants(self) -> None:
        line = "{version:1,2}UniqueFlaskFullInstantRecovery1"

        occurrence = parse_mod_line(line, line_number=20)

        self.assertIsNotNone(occurrence)
        self.assertEqual(occurrence.mod_id, "UniqueFlaskFullInstantRecovery1")
        self.assertEqual(occurrence.variant_numbers, ())
        self.assertEqual(occurrence.version_numbers, (1, 2))

    def test_parses_combined_tags_in_either_order(self) -> None:
        for prefix in (
            "{version:1,2}{variant:3}",
            "{variant:3}{version:1,2}",
        ):
            with self.subTest(prefix=prefix):
                line = prefix + "ExampleMod[10,10]"

                occurrence = parse_mod_line(line, line_number=17)

                self.assertIsNotNone(occurrence)
                self.assertEqual(occurrence.version_numbers, (1, 2))
                self.assertEqual(occurrence.variant_numbers, (3,))
                self.assertEqual(occurrence.mod_id, "ExampleMod")

                start = occurrence.id_start_index
                end = occurrence.id_end_index

                self.assertEqual(line[:start], prefix)
                self.assertEqual(line[start:end], "ExampleMod")
                self.assertEqual(line[end:], "[10,10]")

    def test_parses_decorated_mod_line_and_preserves_its_span(self) -> None:
        line = "{variant:2}MovementVelocityUniqueBootsDexInt4[20,20]"

        occurrence = parse_mod_line(line, line_number=17)

        self.assertIsNotNone(occurrence)
        self.assertEqual(occurrence.line_number, 17)
        self.assertEqual(occurrence.raw_line, line)
        self.assertEqual(
            occurrence.mod_id,
            "MovementVelocityUniqueBootsDexInt4"
        )
        self.assertEqual(occurrence.variant_numbers, (2,))
        self.assertEqual(
            line[occurrence.id_start_index:occurrence.id_end_index],
            occurrence.mod_id
        )
        self.assertEqual(
            line[:occurrence.id_start_index],
            "{variant:2}",
        )
        self.assertEqual(
            line[occurrence.id_end_index:],
            "[20,20]",
        )

    def test_finds_known_mod_occurrences_in_a_block(self) -> None:
        blocks = load_unique_blocks(VARIANT_FIXTURE_PATH)

        occurrences = find_mod_occurrences(
            blocks[0],
            known_mod_ids={"OldMod", "CurrentMod"},
        )

        self.assertEqual(len(occurrences), 2)
        self.assertEqual(
            tuple(occurrence.mod_id for occurrence in occurrences),
            ("OldMod", "CurrentMod"),
        )
        self.assertEqual(
            tuple(occurrence.line_number for occurrence in occurrences),
            (8, 9),
        )
        self.assertEqual(occurrences[0].variant_numbers, (1,))
        self.assertEqual(occurrences[1].variant_numbers, (2,))


    def test_identifies_mods_that_apply_to_current_variants(self) -> None:
        block = load_unique_blocks(VARIANT_FIXTURE_PATH)[0]

        occurrences = find_mod_occurrences(
            block,
            known_mod_ids={"OldMod", "CurrentMod", "SharedMod"},
        )
        occurrences_by_id = {
            occurrence.mod_id: occurrence
            for occurrence in occurrences
        }

        self.assertFalse(
            applies_to_current_variant(
                block,
                occurrences_by_id["OldMod"],
            )
        )
        self.assertTrue(
            applies_to_current_variant(
                block,
                occurrences_by_id["CurrentMod"],
            )
        )
        self.assertTrue(
            applies_to_current_variant(
                block,
                occurrences_by_id["SharedMod"],
            )
        )

    def test_filters_mods_by_version_and_named_variant(self) -> None:
        block = load_unique_blocks(VERSION_FIXTURE_PATH)[0]

        occurrences = find_mod_occurrences(
            block,
            known_mod_ids={"OldMod", "CurrentMod"},
        )

        eligibility = {
            occurrence.mod_id: applies_to_current_variant(
                block,
                occurrence,
            )
            for occurrence in occurrences
        }

        self.assertEqual(
            eligibility,
            {
                "OldMod": False,
                "CurrentMod": True,
            },
        )

    def test_current_named_variants(self) -> None:
        cases = (
            (("Mercenary", "Ranger"), (1, 2)),
            (("Pre 0.4.0", "Equipment", "Skill Gems"), (2, 3)),
            (("Fire (Pre 0.2.1 )", "Fire"), (2,)),
            (("Spirit (Pre 0.4.0)", "Spirit", "Pre 0.4.0", "Current"), (2, 4)),
            (("0.2.0", "0.3.0", "0.5.0", "Current"), (4,)),
        )

        for labels, expected in cases:
            with self.subTest(labels=labels):
                block = UniqueBlock(
                    name="Example Item",
                    start_line=1,
                    variants=labels,
                    lines=tuple(
                        f"{{variant:{n}}}ExampleMod"
                        for n in range(1, len(labels) + 1)
                    ),
                )

                occurrences = find_mod_occurrences(block, {"ExampleMod"})
                actual = tuple(
                    mod.variant_numbers[0]
                    for mod in occurrences
                    if applies_to_current_variant(block, mod)
                )

                self.assertEqual(actual, expected)

    def test_finds_base_types_that_apply_to_current_variant(self) -> None:
        ordinary_block = load_unique_blocks(FIXTURE_PATH)[0]
        variant_block = load_unique_blocks(VARIANT_FIXTURE_PATH)[0]

        ordinary_base_types = find_current_base_types(
            ordinary_block,
            known_base_types={"Iron Greaves", "Titan Greaves"},
        )
        variant_base_types = find_current_base_types(
            variant_block,
            known_base_types={"Iron Greaves", "Titan Greaves"},
        )

        self.assertEqual(
            ordinary_base_types,
            ("Iron Greaves",),
        )
        self.assertEqual(
            variant_base_types,
            ("Titan Greaves",),
        )

    def test_mod_group_preserves_both_variants(self) -> None:
        block = UniqueBlock(
            name="Sculpted Suffering",
            start_line=96,
            variants=("Pre 0.3.0", "Current"),
            lines=(
                "Sculpted Suffering",
                "Warpick",
                "Variant: Pre 0.3.0",
                "Variant: Current",
                "League: Dawn of the Hunt",
                "Implicits: 2",
                "{variant:1}MaceImplicitCriticalMultiplier1[10,15]",
                "{variant:2}MaceImplicitCriticalMultiplier1",
                "UniqueLocalAddedPhysicalDamage18",
            ),
        )

        mods = find_mod_occurrences(
            block,
            {
                "MaceImplicitCriticalMultiplier1",
                "UniqueLocalAddedPhysicalDamage18",
            },
        )

        self.assertEqual(
            [(m.line_number, m.variant_numbers, m.mod_group) for m in mods],
            [
                (102, (1,), "implicit"),
                (103, (2,), "implicit"),
                (104, (), "explicit"),
            ],
        )

    def test_mod_group_counts_unrecognized_lines(self) -> None:
        block = UniqueBlock(
            name="Example Helmet",
            start_line=1,
            variants=(),
            lines=(
                "Example Helmet",
                "Iron Crown",
                "Base Implicits: false",
                "Implicits: 3",
                "Grants Skill: Level 10 Example",
                "UnknownMod",
                "FirstMod",
                "SecondMod",
            ),
        )

        mods = find_mod_occurrences(block, {"FirstMod", "SecondMod"})

        self.assertEqual(
            [(m.mod_id, m.mod_group) for m in mods],
            [("FirstMod", "implicit"), ("SecondMod", "explicit")],
        )

if __name__ == "__main__":
    unittest.main()
