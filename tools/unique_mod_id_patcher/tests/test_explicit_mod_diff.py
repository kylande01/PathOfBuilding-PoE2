import unittest

from unique_mod_id_patcher import matcher
from unique_mod_id_patcher.models import ModStat, UniqueItem, UniqueMod
from dataclasses import replace


class ExplicitModDiffTests(unittest.TestCase):
    def test_compares_explicit_ids_across_patches(self) -> None:
        previous = UniqueItem(
            name="Example Staff",
            base_type="Ashen Staff",
            vestigial_observed=False,
            mods=(
                UniqueMod("explicit", "KeptMod", ()),
                UniqueMod("explicit", "OldMod", ()),
                UniqueMod("implicit", "OldImplicit", ()),
            ),
        )

        current = UniqueItem(
            name="Example Staff",
            base_type="Ashen Staff",
            vestigial_observed=False,
            mods=(
                UniqueMod("explicit", "NewMod", ()),
                UniqueMod("explicit", "KeptMod", ()),
                UniqueMod("implicit", "NewImplicit", ()),
            ),
        )

        diff = matcher.compare_explicit_mod_ids(previous, current)

        self.assertEqual(diff.removed_ids, {"OldMod"})
        self.assertEqual(diff.added_ids, {"NewMod"})
        self.assertEqual(diff.retained_ids, {"KeptMod"})

    def test_distinguishes_range_and_stat_changes(self) -> None:
        life = ModStat("maximum_life", 20, 30)
        mana = ModStat("maximum_mana", 10, 15)

        previous = UniqueItem(
            name="Example Ring",
            base_type="Gold Ring",
            vestigial_observed=False,
            mods=(
                UniqueMod("explicit", "RangeMod", (life,)),
                UniqueMod("explicit", "StatMod", (life,)),
                UniqueMod("explicit", "ReorderedMod", (life, mana)),
            ),
        )

        current = replace(
            previous,
            mods=(
                UniqueMod("explicit", "RangeMod", (replace(life, maximum=40),)),
                UniqueMod("explicit", "StatMod", (replace(life, stat_id="armour"),)),
                UniqueMod("explicit", "ReorderedMod", (mana, life)),
            ),
        )

        diff = matcher.compare_explicit_mod_ids(previous, current)

        self.assertEqual(
            diff.retained_ids,
            {"RangeMod", "StatMod", "ReorderedMod"},
        )
        self.assertEqual(diff.range_changed_ids, {"RangeMod"})
        self.assertEqual(diff.stat_changed_ids, {"StatMod"})

    def test_preserves_before_and_after_stats(self) -> None:
        life = ModStat("maximum_life", 20, 30)
        mana = ModStat("maximum_mana", 10, 15)
        higher_life = replace(life, maximum=40)
        armour = replace(life, stat_id="armour")

        previous = UniqueItem(
            name="Example Ring",
            base_type="Gold Ring",
            vestigial_observed=False,
            mods=(
                UniqueMod("explicit", "RangeMod", (life, mana)),
                UniqueMod("explicit", "StatMod", (life,)),
                UniqueMod("explicit", "ReorderedMod", (life, mana)),
            ),
        )

        current = replace(
            previous,
            mods=(
                UniqueMod("explicit", "RangeMod", (mana, higher_life)),
                UniqueMod("explicit", "StatMod", (armour,)),
                UniqueMod("explicit", "ReorderedMod", (mana, life)),
            ),
        )

        diff = matcher.compare_explicit_mod_ids(previous, current)

        self.assertCountEqual(
            [
                (change.mod_id, change.previous_stats, change.current_stats)
                for change in diff.change_details
            ],
            [
                ("RangeMod", (life, mana), (mana, higher_life)),
                ("StatMod", (life,), (armour,)),
            ],
        )

    def test_rejects_mismatched_item_identities(self) -> None:
        previous = UniqueItem(
            name="Sunsplinter",
            base_type="Array Buckler",
            vestigial_observed=False,
            mods=(UniqueMod("explicit", "KeptMod", ()),),
        )

        cases = (
            replace(previous, name="Other Buckler"),
            replace(previous, base_type="Runemastered Array Buckler"),
        )

        for current in cases:
            with self.subTest(name=current.name, base_type=current.base_type):
                with self.assertRaises(ValueError):
                    matcher.compare_explicit_mod_ids(previous, current)


if __name__ == "__main__":
    unittest.main()