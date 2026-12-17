import unittest
from dataclasses import replace

from unique_mod_id_patcher import matcher
from unique_mod_id_patcher.models import (
    ImplicitVerdict,
    ModStat,
    UniqueItem,
    UniqueMod,
)


class ImplicitModDiffTests(unittest.TestCase):
    def test_keeps_ids_separate_by_group(self) -> None:
        previous = UniqueItem(
            name="Example Belt",
            base_type="Double Belt",
            vestigial_observed=False,
            mods=(
                UniqueMod("implicit", "MovedMod", ()),
                UniqueMod("explicit", "KeptMod", ()),
            ),
        )

        current = replace(
            previous,
            mods=(
                UniqueMod("implicit", "NewMod", ()),
                UniqueMod("explicit", "MovedMod", ()),
                UniqueMod("explicit", "KeptMod", ()),
            ),
        )

        implicit = matcher.compare_implicit_mod_ids(previous, current)
        explicit = matcher.compare_explicit_mod_ids(previous, current)

        self.assertEqual(implicit.removed_ids, {"MovedMod"})
        self.assertEqual(implicit.added_ids, {"NewMod"})
        self.assertFalse(implicit.retained_ids)
        self.assertEqual(explicit.added_ids, {"MovedMod"})
        self.assertEqual(explicit.retained_ids, {"KeptMod"})
        self.assertFalse(explicit.removed_ids)

    def test_detects_implicit_only_changes(self) -> None:
        life = ModStat("maximum_life", 20, 30)
        higher_life = replace(life, maximum=40)
        mana = replace(life, stat_id="maximum_mana")

        previous = UniqueItem(
            name="Example Ring",
            base_type="Gold Ring",
            vestigial_observed=False,
            mods=(
                UniqueMod("implicit", "RangeMod", (life,)),
                UniqueMod("implicit", "StatMod", (life,)),
            ),
        )

        current = replace(
            previous,
            mods=(
                UniqueMod("implicit", "RangeMod", (higher_life,)),
                UniqueMod("implicit", "StatMod", (mana,)),
            ),
        )

        implicit = matcher.compare_implicit_mod_ids(previous, current)
        explicit = matcher.compare_explicit_mod_ids(previous, current)

        self.assertEqual(implicit.retained_ids, {"RangeMod", "StatMod"})
        self.assertEqual(implicit.range_changed_ids, {"RangeMod"})
        self.assertEqual(implicit.stat_changed_ids, {"StatMod"})
        self.assertTrue(implicit.has_changes)
        self.assertFalse(explicit.has_changes)

    def test_base_implicit_text(self) -> None:
        slots = "BeltImplicitCharmSlots2"
        charges = "BeltImplicitIncreasedCharmChargesGained1"

        item = UniqueItem(
            "Bijouborne",
            "Double Belt",
            False,
            (
                UniqueMod("implicit", slots, ()),
                UniqueMod("implicit", charges, ()),
                UniqueMod("explicit", "UniqueAdditionalCharm3", ()),
            ),
        )

        slot_text = "Has (1-2) Charm Slot"
        charge_text = "(20-30)% increased Charm Charges gained"

        texts = {
            slots: (slot_text,),
            charges: (charge_text,),
        }

        expected = ImplicitVerdict

        cases = (
            (
                "reordered",
                (charge_text, slot_text),
                texts,
                expected.MATCH,
            ),
            (
                "old base",
                ("Has (1-3) Charm Slot", charge_text),
                texts,
                expected.MISMATCH,
            ),
            (
                "duplicate",
                (slot_text, charge_text, slot_text),
                texts,
                expected.MISMATCH,
            ),
            (
                "missing base",
                None,
                texts,
                expected.UNKNOWN,
            ),
            (
                "missing mod",
                (slot_text, charge_text),
                {slots: (slot_text,)},
                expected.UNKNOWN,
            ),
        )

        for reason, lines, catalog, verdict in cases:
            with self.subTest(reason=reason):
                result = matcher.classify_base_implicit_text(
                    item,
                    base_lines=lines,
                    mod_texts=catalog,
                )

                self.assertEqual(result, verdict)

    def test_base_implicit_ids(self) -> None:
        item = UniqueItem("Example", "Ring", False, (
            UniqueMod("implicit", "A", ()),
            UniqueMod("implicit", "B", ()),
            UniqueMod("explicit", "C", ()),
        ))
        empty = replace(item, mods=())

        cases = (
            (item, {"Ring": ("B", "A")}, ImplicitVerdict.MATCH),
            (item, {"Ring": ("A", "B", "B")}, ImplicitVerdict.MISMATCH),
            (item, {"Ring": ()}, ImplicitVerdict.MISMATCH),
            (empty, {"Ring": ()}, ImplicitVerdict.MATCH),
            (empty, {}, ImplicitVerdict.UNKNOWN),
        )

        for current, lookup, expected in cases:
            with self.subTest(lookup=lookup, item=current):
                self.assertEqual(
                    matcher.classify_base_implicit_ids(current, ids_by_base=lookup),
                    expected,
                )

    def test_charm_slot_review(self) -> None:
        charges = "BeltImplicitIncreasedCharmChargesGained1"
        slots = "BeltImplicitCharmSlots2"
        item = UniqueItem("Bijouborne", "Double Belt", False, (
            UniqueMod("implicit", charges, ()),
            UniqueMod("implicit", slots, ()),
        ))

        cases = (
            ((charges,), "CHARM_SLOT_REVIEW"),
            ((charges, slots), "MATCH"),
            ((charges, "BeltImplicitCharmSlots3"), "MISMATCH"),
            (("OtherMod",), "MISMATCH"),
            ((), "MISMATCH"),
        )

        for base_ids, expected in cases:
            with self.subTest(base_ids=base_ids):
                result = matcher.classify_base_implicit_ids(
                    item, ids_by_base={item.base_type: base_ids},
                )
                self.assertEqual(result.name, expected)


if __name__ == "__main__":
    unittest.main()