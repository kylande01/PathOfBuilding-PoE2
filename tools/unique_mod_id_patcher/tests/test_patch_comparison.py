import unittest
from dataclasses import replace

from unique_mod_id_patcher import matcher, models
from unique_mod_id_patcher.models import (
    PatchSkipReason,
    UniqueBlock,
    UniqueDataset,
    UniqueItem,
    UniqueMod,
)


class PatchComparisonTests(unittest.TestCase):
    def test_compares_only_the_base_present_in_pob(self) -> None:
        block = UniqueBlock(
            name="Example Ring",
            start_line=1,
            lines=("Example Ring", "Gold Ring", "OldMod"),
            variants=(),
        )

        old = UniqueItem(
            name="Example Ring",
            base_type="Gold Ring",
            vestigial_observed=False,
            mods=(UniqueMod("explicit", "OldMod", ()),),
        )
        new = replace(
            old,
            mods=(UniqueMod("explicit", "NewMod", ()),),
        )
        other = replace(old, base_type="Iron Ring")

        previous = UniqueDataset("Old", (other, old))
        current = UniqueDataset("New", (new, other))

        comparisons = matcher.compare_patch_blocks(
            (block,),
            previous=previous,
            current=current,
        )

        self.assertEqual(len(comparisons), 1)
        item, diff = comparisons[0]
        self.assertEqual(item, new)
        self.assertEqual(diff.removed_ids, {"OldMod"})
        self.assertEqual(diff.added_ids, {"NewMod"})

    def test_skips_unsafe_matches_and_keeps_processing(self) -> None:
        block = UniqueBlock(
            name="Example Ring",
            start_line=1,
            lines=("Example Ring", "Gold Ring", "LifeMod"),
            variants=(),
        )
        item = UniqueItem(
            "Example Ring", "Gold Ring", False,
            (UniqueMod("explicit", "LifeMod", ()),),
        )
        other_base = replace(item, base_type="Iron Ring")

        valid_block = replace(
            block,
            name="Second Ring",
            start_line=6,
            lines=("Second Ring", "Gold Ring", "LifeMod"),
        )
        valid = replace(item, name="Second Ring")

        cases = (
            (PatchSkipReason.MISSING_CURRENT_NAME, (item,), ()),
            (PatchSkipReason.MISSING_PREVIOUS_NAME, (), (item,)),
            (PatchSkipReason.CURRENT_BASE_MISMATCH, (item,), (other_base,)),
            (PatchSkipReason.PREVIOUS_BASE_MISMATCH, (other_base,), (item,)),
            (PatchSkipReason.AMBIGUOUS_CURRENT, (item,), (item, item)),
            (PatchSkipReason.AMBIGUOUS_PREVIOUS, (item, item), (item,)),
        )

        for expected, old_items, new_items in cases:
            with self.subTest(reason=expected.value):
                result = matcher.analyze_patch_blocks(
                    (block, valid_block),
                    previous=UniqueDataset("Old", old_items + (valid,)),
                    current=UniqueDataset("New", new_items + (valid,)),
                )

                self.assertEqual(
                    result.skipped,
                    (models.SkippedPatchBlock(block, expected),),
                )
                self.assertEqual(len(result.comparisons), 1)
                matched, diff = result.comparisons[0]
                self.assertEqual(matched, valid)
                self.assertFalse(diff.has_changes)

    def test_records_missing_current_name_and_keeps_valid_comparison(self) -> None:
        missing = UniqueBlock(
            name="Missing Ring",
            start_line=12,
            lines=("Missing Ring", "Gold Ring", "LifeMod"),
            variants=(),
        )
        valid = UniqueBlock(
            name="Second Ring",
            start_line=18,
            lines=("Second Ring", "Gold Ring", "LifeMod"),
            variants=(),
        )
        item = UniqueItem(
            "Second Ring", "Gold Ring", False,
            (UniqueMod("explicit", "LifeMod", ()),),
        )
        old_item = replace(item, name="Missing Ring")

        result = matcher.analyze_patch_blocks(
            (missing, valid),
            previous=UniqueDataset("Old", (old_item, item)),
            current=UniqueDataset("New", (item,)),
        )

        self.assertEqual(
            result.comparisons,
            ((item, matcher.compare_explicit_mod_ids(item, item)),),
        )
        self.assertEqual(len(result.skipped), 1)
        skipped = result.skipped[0]
        self.assertEqual(skipped.block, missing)
        self.assertEqual(
            skipped.reason,
            models.PatchSkipReason.MISSING_CURRENT_NAME,
        )

if __name__ == "__main__":
    unittest.main()