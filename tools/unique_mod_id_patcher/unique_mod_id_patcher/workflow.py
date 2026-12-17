from pathlib import Path

from .base_implicit_loader import (
    load_base_implicits,
    read_base_implicit_ids,
)
from .json_loader import load_unique_dataset
from .matcher import (
    analyze_patch_blocks,
    analyze_unique_blocks,
    index_uniques_by_identity,
    review_patch_match,
)
from .models import (
    BlockAnalysis,
    PatchWorkflowResult,
    UniqueBlock,
    UniqueDataset,
)
from .mod_text_loader import load_mod_catalog
from .unique_lua_loader import load_unique_blocks
from .granted_skill_loader import (
    load_binary_mod_ids,
    load_granted_skill_ids,
)
from dataclasses import replace
from .mod_stat_loader import load_mod_stats
from .version_planner import plan_versions


def analyze_files(
        dataset_path: Path,
        mod_text_path: Path,
        unique_lua_path: Path,
) -> tuple[BlockAnalysis, ...]:
    dataset = load_unique_dataset(dataset_path)
    blocks = load_unique_blocks(unique_lua_path)

    return _analyze_blocks(blocks, dataset, mod_text_path)


def _analyze_blocks(
        blocks: tuple[UniqueBlock, ...],
        dataset: UniqueDataset,
        mod_text_path: Path,
        balance_directory: Path | None = None,
) -> tuple[BlockAnalysis, ...]:
    catalog = load_mod_catalog(mod_text_path)

    base_directory = mod_text_path.parent / "Bases"

    base_implicits = (
        load_base_implicits(base_directory)
        if base_directory.is_dir()
        else {}
    )

    balance_directory = balance_directory or (
        mod_text_path.parent.parent / "Export" / "ggpk" / "data" / "balance"
    )

    granted_skill_ids = load_granted_skill_ids(balance_directory)

    binary_mod_ids = load_binary_mod_ids(balance_directory)

    unique_index = index_uniques_by_identity(dataset)

    return analyze_unique_blocks(
        blocks,
        unique_index,
        catalog.texts,
        base_implicits=base_implicits,
        desecrated_ids=catalog.desecrated_ids,
        granted_skill_ids=granted_skill_ids,
        binary_mod_ids=binary_mod_ids,
    )

def _load_base_ids(
    mod_text_path: Path | None,
    balance: Path | None = None,
) -> dict[str, tuple[str, ...]]:
    if mod_text_path is None:
        return {}

    data = mod_text_path.parent
    balance = balance or data.parent / "Export" / "ggpk" / "data" / "balance"

    bases = balance / "baseitemtypes.datc64"
    mods = balance / "mods.datc64"

    if not bases.is_file() or not mods.is_file():
        return {}

    ids = read_base_implicit_ids(bases.read_bytes(), mods.read_bytes())

    return load_base_implicits(data / "Bases", ids_by_base=ids)

def analyze_patch_files(
    *,
    previous_path: Path,
    current_path: Path,
    unique_lua_paths: tuple[Path, ...],
    mod_text_path: Path | None = None,
    patch: str | None = None,
    previous_balance: Path | None = None,
    current_balance: Path | None = None,
) -> PatchWorkflowResult:
    previous = load_unique_dataset(previous_path)
    current = load_unique_dataset(current_path)

    blocks = tuple(
        block
        for path in unique_lua_paths
        for block in load_unique_blocks(path)
    )

    analysis = analyze_patch_blocks(
        blocks,
        previous=previous,
        current=current,
        ids_by_base=_load_base_ids(mod_text_path, current_balance),
    )

    if patch is not None or previous_balance is not None or current_balance is not None:
        if not patch or previous_balance is None or current_balance is None:
            raise ValueError("Supply a patch and both balance directories")

        analysis = plan_versions(
            analysis,
            patch=patch,
            previous_catalog=load_mod_stats(previous_balance),
            current_catalog=load_mod_stats(current_balance),
        )

    reviewed: list[BlockAnalysis] = []

    if mod_text_path is not None and analysis.exact_matches:
        pairs = analysis.exact_matches

        matched = _analyze_blocks(
            tuple(pair.block for pair in pairs),
            current,
            mod_text_path,
            current_balance,
        )

        for block, pair in zip(matched, pairs, strict=True):
            matches = tuple(
                review_patch_match(match, pair)
                for match in block.mod_matches
            )

            reviewed.append(
                replace(block, mod_matches=matches)
            )

    return PatchWorkflowResult(
        previous_league=previous.league_name,
        current_league=current.league_name,
        analysis=analysis,
        reviewed_blocks=tuple(reviewed),
    )