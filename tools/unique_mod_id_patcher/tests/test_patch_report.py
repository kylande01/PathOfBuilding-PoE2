import unittest
from dataclasses import replace

from unique_mod_id_patcher import matcher, report
from unique_mod_id_patcher.models import (
    ModStat,
    BaseMigrationReview,
    ImplicitVerdict,
    ItemComparison,
    PatchSkipReason,
    SkippedPatchBlock,
    UniqueBlock,
    UniqueItem,
    UniqueMod,
)

class PatchReportTests(unittest.TestCase):
    def test_reports_range_and_stat_changes(self) -> None:
        speed = ModStat("base_movement_velocity_+%", 15.0, 15.0)
        damage = ModStat(
            "overkill_damage_%_as_physical_to_nearby_enemies",
            30,
            30,
        )

        previous = UniqueItem(
            name="Trampletoe",
            base_type="Trimmed Greaves",
            vestigial_observed=False,
            mods=(
                UniqueMod("explicit", "UniqueMovementVelocity5", (speed,)),
                UniqueMod("explicit", "UniqueOverkillDamagePhysical1", (damage,)),
            ),
        )

        new_speed = replace(speed, minimum=20, maximum=20)

        new_damage = replace(
            damage,
            stat_id="overkill_damage_%_to_nearby_enemies",
        )

        current = replace(
            previous,
            mods=(
                UniqueMod("explicit", "UniqueMovementVelocity5", (new_speed,)),
                UniqueMod(
                    "explicit",
                    "UniqueOverkillDamagePhysical1",
                    (new_damage,),
                ),
            ),
        )

        diff = matcher.compare_explicit_mod_ids(previous, current)
        result = report.format_item_diff(current, diff)

        self.assertEqual(
            result.splitlines(),
            [
                "Trampletoe (Trimmed Greaves)",
                "Range change: UniqueMovementVelocity5",
                "  Before: base_movement_velocity_+% [15, 15]",
                "  After: base_movement_velocity_+% [20, 20]",
                "Stat ID change: UniqueOverkillDamagePhysical1",
                "  Before: overkill_damage_%_as_physical_to_nearby_enemies [30, 30]",
                "  After: overkill_damage_%_to_nearby_enemies [30, 30]",
            ],
        )

    def test_reports_removed_and_added_ids(self) -> None:
        previous = UniqueItem(
            name="Gloomform",
            base_type="Waxed Jacket",
            vestigial_observed=False,
            mods=(
                UniqueMod("explicit", "UniqueSmokeCloudWhenStationary1", ()),
            ),
        )

        current = replace(
            previous,
            mods=(
                UniqueMod("explicit", "UniqueGrantsShadowIllusion1", ()),
                UniqueMod("explicit", "UniqueDoubleEvasionWhileSprinting1", ()),
                UniqueMod("explicit", "UniqueBlindEnemiesInPresence2", ()),
            ),
        )

        diff = matcher.compare_explicit_mod_ids(previous, current)
        result = report.format_item_diff(current, diff)

        self.assertEqual(
            result.splitlines(),
            [
                "Gloomform (Waxed Jacket)",
                "Removed: UniqueSmokeCloudWhenStationary1",
                "Added: UniqueBlindEnemiesInPresence2",
                "Added: UniqueDoubleEvasionWhileSprinting1",
                "Added: UniqueGrantsShadowIllusion1",
            ],
        )

    def test_patch_details_skip_unchanged_and_sort_by_identity(self) -> None:
        life = UniqueMod("explicit", "LifeMod", (ModStat("life", 10, 20),))
        higher_life = replace(life, stats=(ModStat("life", 10, 30),))
        mana = UniqueMod("explicit", "ManaMod", ())

        gold = UniqueItem("Alpha", "Gold Ring", False, (life,))
        iron = replace(gold, base_type="Iron Ring")
        unchanged = replace(gold, name="Beta")
        zeta = replace(gold, name="Zeta", base_type="Amethyst Ring")

        snapshots = (
            (zeta, replace(zeta, mods=())),
            (iron, replace(iron, mods=(life, mana))),
            (unchanged, unchanged),
            (gold, replace(gold, mods=(higher_life,))),
        )

        comparisons = tuple(
            (current, matcher.compare_explicit_mod_ids(previous, current))
            for previous, current in snapshots
        )

        result = report.format_patch_details(comparisons)

        self.assertEqual(
            result,
            "\n".join([
                "Alpha (Gold Ring)",
                "Range change: LifeMod",
                "  Before: life [10, 20]",
                "  After: life [10, 30]",
                "",
                "Alpha (Iron Ring)",
                "Added: ManaMod",
                "",
                "Zeta (Amethyst Ring)",
                "Removed: LifeMod",
            ]),
        )

    def test_patch_summary_counts_items_and_modifiers(self) -> None:
        life = UniqueMod("explicit", "LifeMod", (ModStat("life", 10, 20),))
        higher_life = replace(life, stats=(ModStat("life", 10, 30),))

        defence = UniqueMod("explicit", "DefenceMod", (ModStat("armour", 5, 10),))
        evasion = replace(defence, stats=(ModStat("evasion", 5, 10),))

        old = UniqueMod("explicit", "OldMod", ())
        new_a = UniqueMod("explicit", "NewModA", ())
        new_b = UniqueMod("explicit", "NewModB", ())

        alpha = UniqueItem("Alpha", "Gold Ring", False, (life, old))
        beta = UniqueItem("Beta", "Iron Ring", False, (defence,))
        gamma = UniqueItem("Gamma", "Ruby Ring", False, (life,))

        snapshots = (
            (alpha, replace(alpha, mods=(higher_life, new_a, new_b))),
            (beta, replace(beta, mods=(evasion,))),
            (gamma, gamma),
        )
        comparisons = tuple(
            (current, matcher.compare_explicit_mod_ids(previous, current))
            for previous, current in snapshots
        )
        result = report.format_patch_summary(
            comparisons,
            previous_league="Forbidden Rites",
            current_league="Conquerors of Wraeclast",
        )
        self.assertEqual(
            result.splitlines(),
            [
                "Unique Item Patch Comparison",
                "Forbidden Rites -> Conquerors of Wraeclast",
                "",
                "Items compared: 3",
                "Items changed: 2",
                "Items unchanged: 1",
                "Items requiring implicit review: 0"
                "",
                "Modifiers removed: 1",
                "Modifiers added: 2",
                "Modifier ranges changed: 1",
                "Modifier stat IDs changed: 1",
                "",
                "Total modifier changes: 5",
            ],
        )

    def test_patch_report_combines_summary_and_details(self) -> None:
        previous = UniqueItem("Alpha", "Gold Ring", False, ())
        current = replace(
            previous,
            mods=(UniqueMod("explicit", "LifeMod", ()),),
        )
        beta = UniqueItem("Beta", "Iron Ring", False, ())

        comparisons = (
            (current, matcher.compare_explicit_mod_ids(previous, current)),
            (beta, matcher.compare_explicit_mod_ids(beta, beta)),
        )
        leagues = {"previous_league": "Old", "current_league": "New"}

        summary = report.format_patch_summary(comparisons, **leagues)
        result = report.format_patch_report(comparisons, **leagues)

        self.assertEqual(
            result,
            summary + "\n\nAlpha (Gold Ring)\nAdded: LifeMod",
        )

    def test_patch_report_omits_empty_details(self) -> None:
        item = UniqueItem("Beta", "Iron Ring", False, ())
        diff = matcher.compare_explicit_mod_ids(item, item)
        comparisons = ((item, diff),)
        leagues = {"previous_league": "Old", "current_league": "New"}

        summary = report.format_patch_summary(comparisons, **leagues)
        result = report.format_patch_report(comparisons, **leagues)

        self.assertEqual(result, summary)

    def test_patch_report_lists_skipped_blocks_without_comparisons(self) -> None:
        alpha = UniqueBlock("Alpha", 12, ("Alpha", "Gold Ring"), ())
        beta = UniqueBlock("Beta", 25, ("Beta", "Iron Ring"), ())
        gamma = UniqueBlock("Gamma", 40, ("Gamma", "Gold Ring"), ())
        skipped = (
            SkippedPatchBlock(beta, PatchSkipReason.PREVIOUS_BASE_MISMATCH),
            SkippedPatchBlock(alpha, PatchSkipReason.MISSING_CURRENT_NAME),
            SkippedPatchBlock(gamma, PatchSkipReason.MISSING_CURRENT_NAME),
        )
        leagues = {"previous_league": "Old", "current_league": "New"}

        summary = report.format_patch_summary((), **leagues)
        result = report.format_patch_report((), skipped=skipped, **leagues)

        self.assertEqual(
            result,
            summary + "\n\n" + "\n".join([
                "Skipped items: 3",
                "Missing current name: 2",
                "  Alpha (line 12)",
                "  Gamma (line 40)",
                "Current base mismatch: 0",
                "Ambiguous current identity: 0",
                "Missing previous name: 0",
                "Previous base mismatch: 1",
                "  Beta (line 25)",
                "Ambiguous previous identity: 0",
            ]),
        )

    def test_implicit_verdict_in_report(self) -> None:
        old = UniqueItem("Example", "Double Belt", False, ())
        new = replace(old, mods=(UniqueMod("implicit", "SlotMod", ()),))
        block = UniqueBlock(old.name, 1, (old.name, old.base_type), ())
        same = matcher.compare_explicit_mod_ids(old, new)

        pair = ItemComparison(
            block, old, new, same, matcher.compare_implicit_mod_ids(old, new),
            ImplicitVerdict.CHARM_SLOT_REVIEW,
        )

        migration = BaseMigrationReview(
            block, replace(old, base_type="Old Belt"), old,
            same, same, ImplicitVerdict.MATCH,
        )

        self.assertIn(
            "Base implicit IDs: Charm slot review",
            report.format_patch_details((pair,)),
        )
        self.assertIn(
            "Base implicit IDs: Match",
            report.format_migration_reviews((migration,)),
        )

if __name__ == "__main__":
    unittest.main()