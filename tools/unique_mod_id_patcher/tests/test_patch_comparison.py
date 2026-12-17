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
        other_bases = (
            replace(item, base_type="Iron Ring"),
            replace(item, base_type="Silver Ring"),
        )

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
            (PatchSkipReason.CURRENT_BASE_MISMATCH, (item,), other_bases,),
            (PatchSkipReason.PREVIOUS_BASE_MISMATCH, other_bases, (item,)),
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

    def test_base_migration_pairs_standard_beetlebite(self) -> None:
        old = UniqueItem("Beetlebite", "Velour Shoes", False, ())
        new = replace(old, base_type="Threaded Shoes")
        old_rune = replace(old, base_type="Runemastered Velour Shoes")
        new_rune = replace(new, base_type="Runemastered Threaded Shoes")

        previous = matcher.index_uniques_by_identity(
            UniqueDataset("Old", (old_rune, old))
        )
        current = matcher.index_uniques_by_identity(
            UniqueDataset("New", (new_rune, new))
        )

        for base in (old.base_type, new.base_type):
            with self.subTest(lua_base=base):
                block = UniqueBlock(old.name, 232, (old.name, base), ())
                pair = matcher.find_base_migration(block, previous, current)
                self.assertEqual(pair, (old, new))

    def test_base_migration_rejects_ambiguous_current_bases(self) -> None:
        old = UniqueItem("Example Ring", "Gold Ring", False, ())
        silver = replace(old, base_type="Silver Ring")
        iron = replace(old, base_type="Iron Ring")
        block = UniqueBlock(old.name, 1, (old.name, old.base_type), ())

        previous = matcher.index_uniques_by_identity(
            UniqueDataset("Old", (old,))
        )
        current = matcher.index_uniques_by_identity(
            UniqueDataset("New", (silver, iron))
        )

        self.assertIsNone(matcher.find_base_migration(block, previous, current))

    def test_compare_base_migration_beetlebite(self) -> None:
        speed = models.ModStat("base_movement_velocity_+%", 20, 30)
        slower = replace(speed, minimum=15, maximum=20)
        old = UniqueItem(
            "Beetlebite", "Velour Shoes", False,
            (
                UniqueMod("explicit", "UniqueMovementVelocity21", (speed,)),
                UniqueMod("explicit", "UniqueThornsDamageIncrease1", ()),
            ),
        )
        new = replace(
            old,
            base_type="Threaded Shoes",
            mods=(
                UniqueMod("explicit", "UniqueMovementVelocity21", (slower,)),
                UniqueMod("explicit", "UniqueGrantsBeetleSwarmSkill1", ()),
                UniqueMod("implicit", "BootsImplicitMovementSpeedVerisium1", ()),
            ),
        )
        block = UniqueBlock(old.name, 232, (old.name, old.base_type), ())
        previous = matcher.index_uniques_by_identity(UniqueDataset("Old", (old,)))
        current = matcher.index_uniques_by_identity(UniqueDataset("New", (new,)))

        with self.assertRaises(ValueError):
            matcher.compare_explicit_mod_ids(old, new)

        review = matcher.compare_base_migration(block, previous, current)
        if review is None:
            self.fail("Expected a Beetlebite migration review")

        self.assertEqual(review.block, block)
        self.assertEqual(review.previous, old)
        self.assertEqual(review.current, new)
        self.assertEqual(review.diff.removed_ids, {"UniqueThornsDamageIncrease1"})
        self.assertEqual(review.diff.added_ids, {"UniqueGrantsBeetleSwarmSkill1"})
        self.assertEqual(review.diff.range_changed_ids, {"UniqueMovementVelocity21"})

    def test_compare_base_migration_keeps_base_only_changes(self) -> None:
        old = UniqueItem("Hyrri's Ire", "Armoured Vest", False, ())
        new = replace(old, base_type="Adorned Coat")
        block = UniqueBlock(new.name, 221, (new.name, new.base_type), ())
        previous = matcher.index_uniques_by_identity(UniqueDataset("Old", (old,)))
        current = matcher.index_uniques_by_identity(UniqueDataset("New", (new,)))

        review = matcher.compare_base_migration(block, previous, current)
        if review is None:
            self.fail("Expected a review even with identical explicit mods")

        self.assertFalse(review.diff.has_changes)

    def test_routes_base_migrations_to_review(self) -> None:
        old = UniqueItem("Beetlebite", "Velour Shoes", False, ())
        new = replace(old, base_type="Threaded Shoes")
        ring = UniqueItem("Example Ring", "Gold Ring", False, ())
        exact = UniqueBlock(ring.name, 1, (ring.name, ring.base_type), ())

        previous = UniqueDataset("Old", (old, ring))
        current = UniqueDataset("New", (ring, new))

        for base in (old.base_type, new.base_type):
            with self.subTest(lua_base=base):
                block = UniqueBlock(old.name, 232, (old.name, base), ())
                result = matcher.analyze_patch_blocks(
                    (block, exact),
                    previous=previous,
                    current=current,
                )

                self.assertEqual(len(result.migration_reviews), 1)
                review = result.migration_reviews[0]
                self.assertEqual(review.block, block)
                self.assertEqual(review.previous, old)
                self.assertEqual(review.current, new)
                self.assertFalse(review.diff.has_changes)
                self.assertEqual(result.skipped, ())
                self.assertEqual(
                    [item for item, _ in result.comparisons],
                    [ring],
                )

    def test_mod_groups_on_exact_match(self) -> None:
        life = UniqueMod("explicit", "LifeMod", ())
        old = UniqueItem(
            "Example Belt", "Double Belt", False,
            (life, UniqueMod("implicit", "OldImplicit", ())),
        )
        new = replace(
            old,
            mods=(life, UniqueMod("implicit", "NewImplicit", ())),
        )
        block = UniqueBlock(
            old.name, 1, (old.name, old.base_type, "LifeMod"), ()
        )

        result = matcher.analyze_patch_blocks(
            (block,),
            previous=UniqueDataset("Old", (old,)),
            current=UniqueDataset("New", (new,)),
        )

        self.assertEqual(len(result.exact_matches), 1)
        match = result.exact_matches[0]
        self.assertEqual(match.current, new)
        self.assertFalse(match.explicit_diff.has_changes)
        self.assertEqual(match.implicit_diff.removed_ids, {"OldImplicit"})
        self.assertEqual(match.implicit_diff.added_ids, {"NewImplicit"})
        self.assertTrue(match.has_changes)

    def test_mod_groups_on_base_migration(self) -> None:
        old = UniqueItem(
            "Beetlebite", "Runemastered Velour Shoes", False,
            (UniqueMod("explicit", "OldMod", ()),),
        )
        speed_id = "BootsImplicitMovementSpeedVerisium1"
        new = replace(
            old,
            base_type="Runemastered Threaded Shoes",
            mods=(
                UniqueMod("explicit", "NewMod", ()),
                UniqueMod("implicit", speed_id, ()),
            ),
        )
        block = UniqueBlock(
            old.name, 1, (old.name, old.base_type, "OldMod"), ()
        )

        result = matcher.analyze_patch_blocks(
            (block,),
            previous=UniqueDataset("Old", (old,)),
            current=UniqueDataset("New", (new,)),
        )

        self.assertEqual(len(result.migration_reviews), 1)
        review = result.migration_reviews[0]
        self.assertEqual(review.implicit_diff.added_ids, {speed_id})
        self.assertEqual(review.explicit_diff.removed_ids, {"OldMod"})
        self.assertEqual(review.explicit_diff.added_ids, {"NewMod"})
        self.assertEqual(result.exact_matches, ())
        self.assertEqual(result.skipped, ())

    def test_patch_replacement_eligibility(self) -> None:
        block = UniqueBlock(
            name="Example Ring",
            start_line=1,
            lines=("Example Ring", "Gold Ring", "OldMod"),
            variants=(),
        )

        old_mod = UniqueMod("explicit", "OldMod", ())
        target = UniqueMod("explicit", "TargetMod", ())

        current = UniqueItem(
            "Example Ring", "Gold Ring", False, (target,)
        )

        texts = {
            "OldMod": ("+30 to Strength",),
            "TargetMod": ("+30 to Strength",),
        }

        match, = matcher.match_block_mods(block, current, texts)

        status = models.ModMatchStatus

        self.assertEqual(match.status, status.REPLACEMENT)

        cases = (
            ("correction", (target,), status.REPLACEMENT),
            ("removed and added", (old_mod,), status.REQUIRES_VERSION_REVIEW),
            ("both existed", (old_mod, target), status.REQUIRES_VERSION_REVIEW),
            ("new target", (), status.REQUIRES_VERSION_REVIEW),
        )

        for label, mods, expected in cases:
            with self.subTest(case=label):
                previous = replace(current, mods=mods)

                result = matcher.analyze_patch_blocks(
                    (block,),
                    previous=UniqueDataset("Old", (previous,)),
                    current=UniqueDataset("New", (current,)),
                )

                comparison, = result.exact_matches

                reviewed = matcher.review_patch_match(
                    match,
                    comparison,
                )

                self.assertEqual(reviewed.status, expected)
                self.assertEqual(
                    reviewed.candidate_ids,
                    ("TargetMod",),
                )

if __name__ == "__main__":
    unittest.main()