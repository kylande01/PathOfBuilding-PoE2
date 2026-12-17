import unittest
from dataclasses import replace
from unique_mod_id_patcher.matcher import analyze_patch_blocks
from unique_mod_id_patcher.models import (
    ModStat,
    ModStatChange,
    ImplicitResolution,
    RangeVerdict,
    UniqueBlock,
    UniqueDataset,
    UniqueItem,
    UniqueMod,
)
from unique_mod_id_patcher.version_planner import (
    classify_range_change,
    normalize_historical_variants,
    preview_explicit_id_version,
    preview_range_version,
)
from unique_mod_id_patcher import version_planner


class VersionPlannerTests(unittest.TestCase):
    def test_previews_enfolding_dawn(self) -> None:
        mod_id = "UniqueAllResistances5"

        lines = (
            "Enfolding Dawn",
            "Pilgrim Vestments",
            "UniqueLocalIncreasedArmourAndEnergyShield6",
            "UniqueIncreasedSpirit1",
            mod_id,
            "UniqueNoManaPerIntelligence1",
        )

        block = UniqueBlock(lines[0], 1, lines, ())

        def snapshot(low: float, high: float) -> UniqueDataset:
            stat = ModStat("base_resist_all_elements_%", low, high)
            mod = UniqueMod("explicit", mod_id, (stat,))
            item = UniqueItem(lines[0], lines[1], False, (mod,))

            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(5.0, 15.0),
            current=snapshot(10.0, 20.0),
        )

        comparison, = result.exact_matches

        stat_id = "base_resist_all_elements_%"

        preview = preview_range_version(
            comparison,
            patch="1.0.0",
            previous_catalog={
                mod_id: (ModStat(stat_id, 5, 15),)
            },
            current_catalog={
                mod_id: (ModStat(stat_id, 10, 20),)
            },
        )

        self.assertEqual(
            preview,
            (
                "Enfolding Dawn",
                "Pilgrim Vestments",
                "Version: Pre 1.0.0",
                "Version: Current",
                "UniqueLocalIncreasedArmourAndEnergyShield6",
                "UniqueIncreasedSpirit1",
                "{version:1}UniqueAllResistances5[5,15]",
                "{version:2}UniqueAllResistances5",
                "UniqueNoManaPerIntelligence1",
            ),
        )

        self.assertEqual(block.lines, lines)

    def test_range_evidence(self) -> None:
        def stat(low: int, high: int) -> ModStat:
            return ModStat("base_arrow_speed_+%", low, high)

        def change(old: ModStat, new: ModStat) -> ModStatChange:
            return ModStatChange(
                "UniqueArrowSpeed1",
                (old,),
                (new,),
            )

        original = stat(50, 100)
        observed = change(original, stat(54, 100))

        cases = (
            ("confirmed", observed, RangeVerdict.CONFIRMED),
            ("unchanged", change(original, original), RangeVerdict.UNCHANGED),
            ("conflict", change(original, stat(60, 100)), RangeVerdict.REVIEW),
            ("missing", None, RangeVerdict.REVIEW),
        )

        for label, binary, expected in cases:
            with self.subTest(case=label):
                self.assertEqual(
                    classify_range_change(observed, binary),
                    expected,
                )

    def test_skips_unconfirmed_range_previews(self) -> None:
        mod_id = "UniqueArrowSpeed1"
        stat_id = "base_arrow_speed_+%"

        lines = ("Quill Rain", "Shortbow", mod_id)
        block = UniqueBlock(lines[0], 1, lines, ())

        def snapshot(low: int) -> UniqueDataset:
            stat = ModStat(stat_id, low, 100)
            mod = UniqueMod("explicit", mod_id, (stat,))
            item = UniqueItem(lines[0], lines[1], False, (mod,))

            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(50),
            current=snapshot(54),
        )

        comparison, = result.exact_matches

        def catalog(low: int) -> dict[str, tuple[ModStat, ...]]:
            return {
                mod_id: (ModStat(stat_id, low, 100),)
            }

        cases = (
            ("unchanged", catalog(50), catalog(50)),
            ("conflicting", catalog(50), catalog(60)),
            ("missing previous", {}, catalog(54)),
            ("missing current", catalog(50), {}),
        )

        for label, before, after in cases:
            with self.subTest(case=label):
                preview = preview_range_version(
                    comparison,
                    patch="1.0.0",
                    previous_catalog=before,
                    current_catalog=after,
                )

                self.assertIsNone(preview)

    def test_previews_foxshade(self) -> None:
        evasion = "UniqueLocalIncreasedEvasionRating2"
        speed = "UniqueMovementVelocityOnFullLife1"

        lines = (
            "Foxshade",
            "Quilted Vest",
            evasion,
            "UniqueDexterity8",
            speed,
            "UniqueGlobalEvasionOnFullLife1",
        )

        block = UniqueBlock(lines[0], 1, lines, ())

        def snapshot(low: int, high: int, movement: int) -> UniqueDataset:
            rating = ModStat("local_base_evasion_rating", low, high)

            velocity = ModStat(
                "movement_velocity_+%_when_on_full_life",
                movement,
                movement,
            )

            mods = (
                UniqueMod("explicit", evasion, (rating,)),
                UniqueMod("explicit", speed, (velocity,)),
            )

            item = UniqueItem(lines[0], lines[1], False, mods)

            return UniqueDataset("Fixture", (item,))

        previous = snapshot(50, 70, 10)
        current = snapshot(80, 120, 20)

        result = analyze_patch_blocks(
            (block,),
            previous=previous,
            current=current,
        )

        comparison, = result.exact_matches

        def catalog(dataset: UniqueDataset) -> dict[str, tuple[ModStat, ...]]:
            return {
                mod.mod_id: mod.stats
                for mod in dataset.uniques[0].mods
            }

        before = catalog(previous)
        after = catalog(current)

        with self.subTest(case="both confirmed"):
            preview = preview_range_version(
                comparison,
                patch="1.0.0",
                previous_catalog=before,
                current_catalog=after,
            )

            self.assertEqual(
                preview,
                (
                    "Foxshade",
                    "Quilted Vest",
                    "Version: Pre 1.0.0",
                    "Version: Current",
                    "{version:1}UniqueLocalIncreasedEvasionRating2[50,70]",
                    "{version:2}UniqueLocalIncreasedEvasionRating2",
                    "UniqueDexterity8",
                    "{version:1}UniqueMovementVelocityOnFullLife1[10,10]",
                    "{version:2}UniqueMovementVelocityOnFullLife1",
                    "UniqueGlobalEvasionOnFullLife1",
                ),
            )

        with self.subTest(case="missing speed evidence"):
            self.assertIsNone(
                preview_range_version(
                    comparison,
                    patch="1.0.0",
                    previous_catalog=before,
                    current_catalog={evasion: after[evasion]},
                )
            )

    def test_multi_stat_preview_uses_current_slot_order(self) -> None:
        mod_id = "UniqueAdditionalElementalGemLevels2"

        lines = ("Example Shield", "Array Buckler", mod_id)
        block = UniqueBlock(lines[0], 1, lines, ())

        def level(element: str, value: int) -> ModStat:
            return ModStat(
                f"{element}_skill_gem_level_+",
                value,
                value,
            )

        fire = level("fire", 1)
        cold = level("cold", 3)
        lightning = level("lightning", 2)

        new_cold = level("cold", 2)
        new_lightning = level("lightning", 1)

        def snapshot(stats: tuple[ModStat, ...]) -> UniqueDataset:
            mod = UniqueMod("explicit", mod_id, stats)
            item = UniqueItem(lines[0], lines[1], False, (mod,))

            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot((cold, fire, lightning)),
            current=snapshot((new_cold, fire, new_lightning)),
        )

        comparison, = result.exact_matches

        for previous in (
            (fire, cold, lightning),
            (lightning, cold, fire),
        ):
            with self.subTest(first_slot=previous[0].stat_id):
                preview = preview_range_version(
                    comparison,
                    patch="1.0.0",
                    previous_catalog={
                        mod_id: previous,
                    },
                    current_catalog={
                        mod_id: (fire, new_cold, new_lightning),
                    },
                )

                self.assertEqual(
                    preview,
                    (
                        "Example Shield",
                        "Array Buckler",
                        "Version: Pre 1.0.0",
                        "Version: Current",
                        "{version:1}UniqueAdditionalElementalGemLevels2[1,1][3,3][2,2]",
                        "{version:2}UniqueAdditionalElementalGemLevels2",
                    ),
                )
    def test_multi_stat_unchanged_ranges(self) -> None:
        mod_id = "UniqueLocalAddedColdDamage8"

        low = ModStat("local_minimum_added_cold_damage", 35, 53)
        high = ModStat("local_maximum_added_cold_damage", 65, 80)
        sample = ModStat(low.stat_id, 36, 52)

        observed = ModStatChange(
            mod_id,
            (high, low),
            (high, sample),
        )

        binary = ModStatChange(
            mod_id,
            (low, high),
            (low, high),
        )

        self.assertEqual(
            classify_range_change(observed, binary),
            RangeVerdict.UNCHANGED,
        )

    def test_previews_lifesprig_id_changes(self) -> None:
        shared = (
            "UniqueIncreasedMana1",
            "UniqueGlobalSpellGemsLevel1",
            "UniqueIncreasedCastSpeed1",
        )
        old = "UniqueLeechLifeOnSpellCast1"
        regen = "UniqueLifeRegenOnSpellCast1"
        overgrow = "UniqueOvergrowPlantAfterSpendingMana1"

        lines = ("Lifesprig", "Attuned Wand", *shared, old)
        block = UniqueBlock(lines[0], 1, lines, ())

        stats = {
            old: (ModStat("leech", 1, 1),),
            regen: (ModStat("regen", 300, 600),),
            overgrow: (ModStat("overgrow", 1, 1),),
        }

        def snapshot(*ids: str) -> UniqueDataset:
            mods = tuple(
                UniqueMod("explicit", mid, stats.get(mid, ()))
                for mid in ids
            )
            item = UniqueItem(lines[0], lines[1], False, mods)
            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(*shared, old),
            current=snapshot(*shared, regen, overgrow),
        )
        comparison, = result.exact_matches

        preview = preview_explicit_id_version(
            comparison,
            patch="1.0.0",
            previous_catalog={old: stats[old]},
            current_catalog=stats,
        )

        self.assertEqual(
            preview,
            (
                "Lifesprig",
                "Attuned Wand",
                "Version: Pre 1.0.0",
                "Version: Current",
                *shared,
                f"{{version:1}}{old}",
                f"{{version:2}}{regen}",
                f"{{version:2}}{overgrow}",
            ),
        )

    def test_rejects_conflicting_id_evidence(self) -> None:
        lines = ("Example Ring", "Gold Ring", "OldMod")
        block = UniqueBlock(lines[0], 1, lines, ())

        old = (ModStat("life", 10, 20),)
        new = (ModStat("mana", 30, 40),)

        def snapshot(mod: UniqueMod) -> UniqueDataset:
            item = UniqueItem(lines[0], lines[1], False, (mod,))
            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(UniqueMod("explicit", "OldMod", old)),
            current=snapshot(UniqueMod("explicit", "NewMod", new)),
        )
        comparison, = result.exact_matches

        cases = (
            ("changed legacy", (ModStat("life", 10, 25),), new),
            ("missing new", old, ()),
            ("wrong stat", old, (ModStat("life", 30, 40),)),
            ("outside range", old, (ModStat("mana", 30, 35),)),
        )

        for reason, legacy, added in cases:
            with self.subTest(reason=reason):
                preview = preview_explicit_id_version(
                    comparison,
                    patch="1.0.0",
                    previous_catalog={"OldMod": old},
                    current_catalog={"OldMod": legacy, "NewMod": added},
                )
                self.assertIsNone(preview)

    def test_removal_only_requires_exact_confirmation(self) -> None:
        kept = "UniqueTailwindOnCriticalStrike1"
        lost = "UniqueLoseTailwindOnHit1"

        lines = (
            "The Black Insignia",
            "Corsair Cap",
            "League: Dawn of the Hunt",
            kept,
            lost,
        )

        block = UniqueBlock(lines[0], 1, lines, ())

        stats = (ModStat("lose_all_tailwind_when_hit", 1, 1),)
        catalog = {lost: stats}

        shared = UniqueMod("explicit", kept, ())
        removed = UniqueMod("explicit", lost, stats)

        def snapshot(*mods: UniqueMod) -> UniqueDataset:
            item = UniqueItem(lines[0], lines[1], False, mods)
            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(shared, removed),
            current=snapshot(shared),
        )

        comparison, = result.exact_matches

        def preview(confirmed: frozenset[str] = frozenset()):
            return preview_explicit_id_version(
                comparison,
                patch="1.0.0",
                previous_catalog=catalog,
                current_catalog=catalog,
                confirmed_removals=confirmed,
            )

        self.assertIsNone(preview())
        self.assertIsNone(preview(frozenset({kept})))
        self.assertIsNone(preview(frozenset({lost, kept})))

        self.assertEqual(
            preview(frozenset({lost})),
            (
                *lines[:3],
                "Version: Pre 1.0.0",
                "Version: Current",
                kept,
                f"{{version:1}}{lost}",
            ),
        )

    def test_combined_id_and_range_preview(self) -> None:
        life = "UniqueIncreasedLife36"
        dex = "UniqueDexterity28"
        agility = "UniqueGainAgilityOnLanding1"

        lines = ("Surefooted Sigil", "Jade Amulet", life, dex)
        block = UniqueBlock(lines[0], 1, lines, ())

        old = (ModStat("additional_dexterity", 5, 15),)
        new = (ModStat("additional_dexterity", 10, 15),)
        added = (
            ModStat(
                "grant_agility_for_X_units_travelled_on_landing",
                60,
                60,
            ),
        )

        def snapshot(*mods: UniqueMod) -> UniqueDataset:
            shared = UniqueMod("explicit", life, ())
            item = UniqueItem(
                lines[0], lines[1], False, (shared, *mods)
            )
            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(UniqueMod("explicit", dex, old)),
            current=snapshot(
                UniqueMod("explicit", dex, new),
                UniqueMod("explicit", agility, added),
            ),
        )

        comparison, = result.exact_matches

        def preview(limits: tuple[ModStat, ...]):
            return preview_explicit_id_version(
                comparison,
                patch="1.0.0",
                previous_catalog={dex: old},
                current_catalog={dex: limits, agility: added},
            )

        self.assertIsNone(
            preview((ModStat("additional_dexterity", 12, 15),))
        )

        self.assertEqual(
            preview(new),
            (
                *lines[:2],
                "Version: Pre 1.0.0",
                "Version: Current",
                life,
                f"{{version:1}}{dex}[5,15]",
                f"{{version:2}}{dex}",
                f"{{version:2}}{agility}",
            ),
        )

    def test_extends_existing_versions_for_olroth(self) -> None:
        old = "UniqueFlaskWardGainedAsGuard1"
        new = "UniqueFlaskWardGainedAsGuard2"
        shared = "UniqueFlaskChargesUsed1"

        versions = ("Pre 0.4.0", "Pre 0.5.0", "Current")

        header = (
            "Olroth's Resolve",
            "Ultimate Life Flask",
            "Source: Drops from unique{Olroth, Origin of the Fall}",
            "Version: Pre 0.4.0",
            "Version: Pre 0.5.0",
        )

        mods = (
            "{version:1,2}UniqueFlaskFullInstantRecovery1",
            shared,
            "{version:1}UniqueFlaskOverhealToGuard1[10,10]",
            "{version:2}UniqueFlaskOverhealToGuard1",
            f"{{version:3}}{old}",
        )

        lines = (*header, "Version: Current", *mods)

        block = UniqueBlock(
            lines[0],
            1,
            lines,
            (),
            versions=versions,
        )

        before = (ModStat("old_guard", 100, 100),)
        after = (ModStat("new_guard", 200, 200),)

        def snapshot(
            mod_id: str,
            stats: tuple[ModStat, ...],
        ) -> UniqueDataset:
            explicit = (
                UniqueMod("explicit", shared, ()),
                UniqueMod("explicit", mod_id, stats),
            )

            item = UniqueItem(
                lines[0], lines[1], False, explicit
            )

            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(old, before),
            current=snapshot(new, after),
        )

        comparison, = result.exact_matches

        preview = preview_explicit_id_version(
            comparison,
            patch="1.0.0",
            previous_catalog={old: before},
            current_catalog={old: before, new: after},
        )

        self.assertEqual(
            preview,
            (
                *header,
                "Version: Pre 1.0.0",
                "Version: Current",
                *mods,
                f"{{version:4}}{new}",
            ),
        )
    
    def test_version_extension_safeguards(self) -> None:
        header = (
            "Example Flask",
            "Ultimate Life Flask",
            "Version: Pre 0.5.0",
            "Version: Current",
        )

        original = (*header, "{version:2}OldMod")
        stats = (ModStat("guard", 10, 20),)

        def snapshot(mod_id: str) -> UniqueDataset:
            mod = UniqueMod("explicit", mod_id, stats)
            item = UniqueItem(header[0], header[1], False, (mod,))
            return UniqueDataset("Fixture", (item,))

        def preview(lines: tuple[str, ...], patch: str = "1.0.0"):
            versions = tuple(
                line.removeprefix("Version: ")
                for line in lines
                if line.startswith("Version: ")
            )

            block = UniqueBlock(
                lines[0], 1, lines, (), versions=versions
            )

            result = analyze_patch_blocks(
                (block,),
                previous=snapshot("OldMod"),
                current=snapshot("NewMod"),
            )

            comparison, = result.exact_matches

            return preview_explicit_id_version(
                comparison,
                patch=patch,
                previous_catalog={"OldMod": stats},
                current_catalog={"OldMod": stats, "NewMod": stats},
            )

        first = preview(original)

        if first is None:
            self.fail("The initial version extension should succeed")

        self.assertIsNone(preview(first))
        self.assertIsNone(preview(original, "0.5.0"))
        self.assertIsNone(preview(original, "0.4.0"))

        cases = (
            ("duplicate index", (*header, "{version:2,2}OldMod")),
            ("unknown index", (*header, "{version:2,3}OldMod")),
            ("untagged removal", (*header, "OldMod")),
            ("existing target", (*original, "{version:1}NewMod")),
        )

        for reason, lines in cases:
            with self.subTest(reason=reason):
                self.assertIsNone(preview(lines))

    def test_historical_variants_preserve_legacy_ranges(self) -> None:
        labels = ("Pre 0.4.0", "Current")

        lines = (
            "Dusk Vigil",
            "Ashen Staff",
            "Variant: Pre 0.4.0",
            "Variant: Current",
            "{variant:2}UniqueDamageGainedAsFire3",
            "{variant:1}UniqueSpellDamageOnWeapon3[60,80]",
            "{variant:2}UniqueSpellDamageOnWeapon3",
            "UniqueLifeGainedFromEnemyDeath9",
        )

        block = UniqueBlock(lines[0], 17, lines, labels)

        result = normalize_historical_variants(block)

        if result is None:
            self.fail("Expected a historical variant conversion")

        self.assertEqual(result.variants, ())
        self.assertEqual(result.versions, labels)
        self.assertEqual(result.start_line, 17)

        self.assertEqual(
            result.lines,
            (
                *lines[:2],
                "Version: Pre 0.4.0",
                "Version: Current",
                "{version:2}UniqueDamageGainedAsFire3",
                "{version:1}UniqueSpellDamageOnWeapon3[60,80]",
                "{version:2}UniqueSpellDamageOnWeapon3",
                "UniqueLifeGainedFromEnemyDeath9",
            ),
        )

        self.assertEqual(block.lines, lines)

    def test_historical_variants_skip_unsafe_cases(self) -> None:
        cases = (
            ("named", "Fire", "{variant:2}ModA"),
            ("grouped", "Pre 0.4.0", "{variant:2}{group:1}ModA"),
            ("selected", "Pre 0.4.0", "Selected Variant: 1"),
            ("invalid index", "Pre 0.4.0", "{variant:3}ModA"),
            ("mixed tags", "Pre 0.4.0", "{version:1}{variant:2}ModA"),
        )

        for reason, label, extra in cases:
            with self.subTest(reason=reason):
                lines = (
                    "Example Staff",
                    "Ashen Staff",
                    f"Variant: {label}",
                    "Variant: Current",
                    extra,
                    "{variant:1}ModB",
                )

                block = UniqueBlock(
                    lines[0], 1, lines, (label, "Current")
                )

                self.assertIsNone(
                    normalize_historical_variants(block)
                )

    def test_dusk_vigil_extends_historical_variants(self) -> None:
        fire = "UniqueDamageGainedAsFire3"
        old = "UniqueSpellDamageOnWeapon3"
        new = "UniqueMoreSpellDamageOnStaff5"

        lines = (
            "Dusk Vigil",
            "Ashen Staff",
            "Variant: Pre 0.4.0",
            "Variant: Current",
            f"{{variant:2}}{fire}",
            f"{{variant:1}}{old}[60,80]",
            f"{{variant:2}}{old}",
        )

        block = UniqueBlock(
            lines[0], 1, lines, ("Pre 0.4.0", "Current")
        )

        kept = (
            ModStat(
                "non_skill_base_all_damage_%_to_gain_as_fire",
                30,
                50,
            ),
        )

        before = (ModStat("spell_damage_+%", 80, 120),)

        after = (
            ModStat("wand_mod_all_spell_damage_+%_final", 52, 59),
        )

        def snapshot(
            mod_id: str,
            stats: tuple[ModStat, ...],
        ) -> UniqueDataset:
            mods = (
                UniqueMod("explicit", fire, kept),
                UniqueMod("explicit", mod_id, stats),
            )

            item = UniqueItem(
                lines[0], lines[1], False, mods
            )

            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(old, before),
            current=snapshot(new, after),
        )

        comparison, = result.exact_matches

        preview = preview_explicit_id_version(
            comparison,
            patch="1.0.0",
            previous_catalog={
                fire: kept,
                old: before,
            },
            current_catalog={
                fire: kept,
                old: before,
                new: after,
            },
        )

        self.assertEqual(
            preview,
            (
                *lines[:2],
                "Version: Pre 0.4.0",
                "Version: Pre 1.0.0",
                "Version: Current",
                f"{{version:2,3}}{fire}",
                f"{{version:1}}{old}[60,80]",
                f"{{version:2}}{old}",
                f"{{version:3}}{new}",
            ),
        )

        self.assertEqual(comparison.block.lines, lines)

    def test_glowswarm_historical_range(self) -> None:
        charges = "UniqueManaFlaskChargeGeneration2"
        guard = "UniqueGuardFromManaFlask1"

        stat_id = "generate_x_charges_for_mana_flasks_per_minute"

        old = (ModStat(stat_id, 10, 15),)
        new = (ModStat(stat_id, 18, 30),)

        lines = (
            "Glowswarm",
            "Lazuli Ring",
            "Variant: Pre 0.5.0",
            "Variant: Current",
            charges,
            f"{{variant:2}}{guard}",
        )

        block = UniqueBlock(
            lines[0], 1, lines, ("Pre 0.5.0", "Current")
        )

        def snapshot(stats: tuple[ModStat, ...]) -> UniqueDataset:
            mods = (
                UniqueMod("explicit", charges, stats),
                UniqueMod("explicit", guard, ()),
            )

            item = UniqueItem(
                lines[0], lines[1], False, mods
            )

            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(old),
            current=snapshot(new),
        )

        comparison, = result.exact_matches

        preview = preview_range_version(
            comparison,
            patch="1.0.0",
            previous_catalog={charges: old},
            current_catalog={charges: new},
        )

        self.assertEqual(
            preview,
            (
                *lines[:2],
                "Version: Pre 0.5.0",
                "Version: Pre 1.0.0",
                "Version: Current",
                f"{{version:1,2}}{charges}[10,15]",
                f"{{version:3}}{charges}",
                f"{{version:2,3}}{guard}",
            ),
        )

    def test_carnage_heart_combined_history(self) -> None:
        old = "UniqueLifeLeechAmount1"
        new = "UniqueLifeLeech3"
        damage = "IncreasedDamageWhileLeechingUnique__3"

        labels = ("Pre 0.4.0", "Pre 0.5.0", "Current")

        lines = (
            "Carnage Heart",
            "Amber Amulet",
            *(f"Variant: {label}" for label in labels),
            f"{{variant:1}}{old}[100,100]",
            f"{{variant:2,3}}{old}",
            f"{{variant:3}}{damage}",
        )

        block = UniqueBlock(lines[0], 1, lines, labels)

        stat = "damage_+%_while_leeching"

        before = {
            old: (
                ModStat("base_life_leech_amount_+%", 100, 200),
            ),
            damage: (ModStat(stat, 25, 50),),
        }

        after = {
            new: (
                ModStat(
                    "base_life_leech_from_physical_attack_damage_permyriad",
                    2500,
                    2500,
                ),
            ),
            damage: (ModStat(stat, 50, 50),),
        }

        def snapshot(
            data: dict[str, tuple[ModStat, ...]],
        ) -> UniqueDataset:
            mods = tuple(
                UniqueMod("explicit", mod_id, stats)
                for mod_id, stats in data.items()
            )

            item = UniqueItem(
                lines[0], lines[1], False, mods
            )

            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(before),
            current=snapshot(after),
        )

        comparison, = result.exact_matches

        def preview(catalog: dict[str, tuple[ModStat, ...]]):
            return preview_explicit_id_version(
                comparison,
                patch="1.0.0",
                previous_catalog=before,
                current_catalog=catalog,
            )

        catalog = {**before, **after}

        self.assertIsNone(
            preview({
                **catalog,
                damage: (ModStat(stat, 40, 45),),
            })
        )

        self.assertEqual(
            preview(catalog),
            (
                *lines[:2],
                "Version: Pre 0.4.0",
                "Version: Pre 0.5.0",
                "Version: Pre 1.0.0",
                "Version: Current",
                f"{{version:1}}{old}[100,100]",
                f"{{version:2,3}}{old}",
                f"{{version:3}}{damage}[25,50]",
                f"{{version:4}}{damage}",
                f"{{version:4}}{new}",
            ),
        )

    def test_original_sin_historical_addition(self) -> None:
        resist = "UniqueChaosResist21"
        convert = "UniqueElementalDamageConvertToChaos1"
        legacy = "UniqueChaosResistanceIsZero1"
        added = "UniqueEnemiesInPresenceHaveNoChaosResistance1"

        lines = (
            "Original Sin",
            "Amethyst Ring",
            "Variant: Pre 0.1.1",
            "Variant: Current",
            f"{{variant:2}}{resist}",
            convert,
            f"{{variant:1}}{legacy}",
        )

        block = UniqueBlock(
            lines[0], 1, lines, ("Pre 0.1.1", "Current")
        )

        stats = (
            ModStat(
                "enemies_in_presence_have_no_chaos_resistance",
                1,
                1,
            ),
        )

        kept = (
            UniqueMod("explicit", resist, ()),
            UniqueMod("explicit", convert, ()),
        )

        new_mod = UniqueMod("explicit", added, stats)

        def snapshot(*mods: UniqueMod) -> UniqueDataset:
            item = UniqueItem(lines[0], lines[1], False, mods)
            return UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=snapshot(*kept),
            current=snapshot(*kept, new_mod),
        )

        comparison, = result.exact_matches

        def preview(evidence: tuple[ModStat, ...]):
            return preview_explicit_id_version(
                comparison,
                patch="1.0.0",
                previous_catalog={},
                current_catalog={added: evidence},
            )

        self.assertIsNone(preview(()))

        self.assertEqual(
            preview(stats),
            (
                *lines[:2],
                "Version: Pre 0.1.1",
                "Version: Pre 1.0.0",
                "Version: Current",
                f"{{version:2,3}}{resist}",
                convert,
                f"{{version:1}}{legacy}",
                f"{{version:3}}{added}",
            ),
        )

    def test_searing_touch_retires_shared_mod(self) -> None:
        old = "UniqueFireDamageOnWeapon1"
        new = "UniqueMoreFireSpellDamageOnWeapon1"
        kept = "UniqueStaffIgniteProliferation1"

        labels = ("Pre 0.4.0", "Current")

        header = (
            "The Searing Touch",
            "Pyrophyte Staff",
            "Variant: Pre 0.4.0",
            "Variant: Current",
        )

        before = (ModStat("fire_damage_+%", 80, 120),)

        after = (
            ModStat(
                "staff_mod_fire_spell_damage_+%_final",
                51,
                62,
            ),
        )

        def snapshot(
            mod_id: str,
            stats: tuple[ModStat, ...],
        ) -> UniqueDataset:
            mods = (
                UniqueMod("explicit", mod_id, stats),
                UniqueMod("explicit", kept, ()),
            )

            item = UniqueItem(
                header[0], header[1], False, mods
            )

            return UniqueDataset("Fixture", (item,))

        def preview(*mods: str):
            lines = (
                *header,
                *mods,
                f"{{variant:2}}{kept}",
            )

            block = UniqueBlock(
                header[0], 1, lines, labels
            )

            result = analyze_patch_blocks(
                (block,),
                previous=snapshot(old, before),
                current=snapshot(new, after),
            )

            comparison, = result.exact_matches

            return preview_explicit_id_version(
                comparison,
                patch="1.0.0",
                previous_catalog={old: before},
                current_catalog={old: before, new: after},
            )

        self.assertIsNone(
            preview(f"{{variant:1}}{old}[60,80]", old)
        )

        self.assertEqual(
            preview(old),
            (
                *header[:2],
                "Version: Pre 0.4.0",
                "Version: Pre 1.0.0",
                "Version: Current",
                f"{{version:1,2}}{old}",
                f"{{version:2,3}}{kept}",
                f"{{version:3}}{new}",
            ),
        )

    def test_plan_versions(self) -> None:
        lines = ("Example", "Gold Ring", "LifeMod")
        block = UniqueBlock("Example", 1, lines, ())
        life = UniqueMod("explicit", "LifeMod", (ModStat("life", 5, 10),))
        more = UniqueMod("explicit", "LifeMod", (ModStat("life", 10, 20),))
        mana = UniqueMod("explicit", "ManaMod", (ModStat("mana", 1, 5),))

        def snapshot(*mods: UniqueMod) -> UniqueDataset:
            item = UniqueItem("Example", "Gold Ring", False, mods)
            return UniqueDataset("Test", (item,))

        legacy = "{version:1}LifeMod[5,10]"
        added = "{version:2}ManaMod"

        for mods, expected in (
            ((more,), (legacy,)),
            ((mana,), (added,)),
            ((more, mana), (legacy, added)),
        ):
            with self.subTest(mods=mods):
                analysis = analyze_patch_blocks(
                    (block,), previous=snapshot(life), current=snapshot(*mods),
                )

                catalog = {"LifeMod": life.stats}
                catalog.update({m.mod_id: m.stats for m in mods})

                planned = version_planner.plan_versions(
                    analysis,
                    patch="1.0.0",
                    previous_catalog={"LifeMod": life.stats},
                    current_catalog=catalog,
                )

                preview = planned.exact_matches[0].version_preview or ()

                for line in expected:
                    self.assertIn(line, preview)

                self.assertIsNone(analysis.exact_matches[0].version_preview)

class ImplicitVersionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.old_id = "MaceImplicitLocalCrushOnHit1"
        self.new_id = "MaceImplicitWarcryExert1"

        self.lines = (
            "Marohi Erqi",
            "Totemic Greatclub",
            "League: Rise of the Abyssal",
            "Base Implicits: false",
            "Implicits: 1",
            self.old_id,
            "UniqueStrengthRequirements3",
        )

        block = UniqueBlock(self.lines[0], 1, self.lines, ())
        mod = UniqueMod("implicit", self.old_id, ())
        item = UniqueItem(
            self.lines[0], self.lines[1], False, (mod,)
        )
        dataset = UniqueDataset("Fixture", (item,))

        result = analyze_patch_blocks(
            (block,),
            previous=dataset,
            current=dataset,
            ids_by_base={self.lines[1]: (self.new_id,)},
        )

        self.pair, = result.exact_matches

    def test_preserves_legacy_implicit(self) -> None:
        preview = version_planner.preview_implicit_version(
            self.pair,
            ImplicitResolution.USE_BINARY,
            "0.4.0",
        )

        self.assertEqual(
            preview,
            (
                "Marohi Erqi",
                "Totemic Greatclub",
                "League: Rise of the Abyssal",
                "Version: Pre 0.4.0",
                "Version: Current",
                "Implicits: 2",
                f"{{version:1}}{self.old_id}",
                f"{{version:2}}{self.new_id}",
                "UniqueStrengthRequirements3",
            ),
        )

    def test_skips_unchanged_resolutions(self) -> None:
        for resolution in (
            ImplicitResolution.UNRESOLVED,
            ImplicitResolution.KEEP_LUA,
            ImplicitResolution.USE_JSON,
        ):
            with self.subTest(resolution=resolution):
                self.assertIsNone(
                    version_planner.preview_implicit_version(
                        self.pair, resolution, "0.4.0"
                    )
                )

    def test_rejects_invalid_patch_numbers(self) -> None:
        for patch in ("", "1.0", "invalid", "0.4.0.1"):
            with self.subTest(patch=patch):
                self.assertIsNone(
                    version_planner.preview_implicit_version(
                        self.pair,
                        ImplicitResolution.USE_BINARY,
                        patch,
                    )
                )

    def test_rejects_unsupported_implicit_changes(self) -> None:
        block = self.pair.block

        cases = (
            replace(self.pair, base_implicit_ids=()),
            replace(self.pair, base_implicit_ids=("A", "B")),
            replace(self.pair, base_implicit_ids=(self.old_id,)),
            replace(self.pair, base_implicit_ids=("Invalid ID!",)),
            replace(
                self.pair,
                block=replace(block, versions=("Current",)),
            ),
            replace(
                self.pair,
                block=replace(block, variants=("Current",)),
            ),
        )

        for index, pair in enumerate(cases):
            with self.subTest(case=index):
                self.assertIsNone(
                    version_planner.preview_implicit_version(
                        pair,
                        ImplicitResolution.USE_BINARY,
                        "0.4.0",
                    )
                )

if __name__ == "__main__":
    unittest.main()