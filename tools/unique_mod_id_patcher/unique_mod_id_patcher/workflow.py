from pathlib import Path

from .json_loader import load_unique_dataset
from .matcher import (
    analyze_patch_blocks,
    analyze_unique_blocks,
    index_uniques_by_identity,
)
from .models import BlockAnalysis, PatchWorkflowResult
from .mod_text_loader import load_mod_texts
from .unique_lua_loader import load_unique_blocks


def analyze_files(
        dataset_path: Path,
        mod_text_path: Path,
        unique_lua_path: Path,
) -> tuple[BlockAnalysis, ...]:
    dataset = load_unique_dataset(dataset_path)
    mod_texts = load_mod_texts(mod_text_path)
    blocks = load_unique_blocks(unique_lua_path)

    unique_index = index_uniques_by_identity(dataset)

    return analyze_unique_blocks(
        blocks,
        unique_index,
        mod_texts,
    )

def analyze_patch_files(
    *,
    previous_path: Path,
    current_path: Path,
    unique_lua_paths: tuple[Path, ...],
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
    )

    return PatchWorkflowResult(
        previous_league=previous.league_name,
        current_league=current.league_name,
        analysis=analysis,
    )