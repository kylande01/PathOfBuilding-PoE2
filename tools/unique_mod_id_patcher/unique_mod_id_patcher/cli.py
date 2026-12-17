import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from .report import (
    format_analysis_report,
    format_patch_report,
    format_version_previews,
)
from .workflow import analyze_files, analyze_patch_files
from .models import ModMatchStatus
from .patcher import write_mod_matches_to_file


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze PoB unique mod IDs."
    )
    parser.add_argument(
        "--dataset",
        required=True,
        type=Path,
        help="Path to the authoritative uniques JSON file.",
    )
    parser.add_argument(
        "--mod-text",
        required=True,
        type=Path,
        help="Path to ModItemExclusive.lua.",
    )
    parser.add_argument(
        "--unique-lua",
        required=True,
        type=Path,
        help="Path to a unique export Lua file."
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Apply every safe replacement to the selected Lua file."
    )
    return parser

def run_compare(arguments: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m unique_mod_id_patcher compare",
        description="Compare two unique datasets against PoB2 exports (read-only).",
        allow_abbrev=False,
    )
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--current", required=True, type=Path)
    parser.add_argument("--unique-dir", required=True, type=Path)
    parser.add_argument(
        "--mod-text",
        type=Path,
        help="Include historical modifier review using ModItemExclusive.lua.",
    )
    parser.add_argument("--patch")
    parser.add_argument("--previous-balance", type=Path)
    parser.add_argument("--current-balance", type=Path)
    args = parser.parse_args(arguments)

    if not args.unique_dir.is_dir():
        parser.error(f"Not a directory: {args.unique_dir}")

    paths = tuple(sorted(
        path for path in args.unique_dir.glob("*.lua") if path.is_file()
    ))
    if not paths:
        parser.error(f"No Lua files found in {args.unique_dir}")

    try:
        result = analyze_patch_files(
            previous_path=args.previous,
            current_path=args.current,
            unique_lua_paths=paths,
            mod_text_path=args.mod_text,
            patch=args.patch,
            previous_balance=args.previous_balance,
            current_balance=args.current_balance,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(format_patch_report(
        result.analysis.exact_matches,
        previous_league=result.previous_league,
        current_league=result.current_league,
        skipped=result.analysis.skipped,
        migration_reviews=result.analysis.migration_reviews,
    ))

    if args.patch is not None:
        print()
        print(format_version_previews(result.analysis.exact_matches))

    if args.mod_text is not None:
        print()
        print("Historical modifier review")
        print(format_analysis_report(
            result.reviewed_blocks,
            show_sources=True,
        ))

    return 0

def main(arguments: Sequence[str] | None = None) -> int:
    if arguments is None:
        arguments = sys.argv[1:]

    if arguments and arguments[0] == "compare":
        return run_compare(arguments[1:])

    parser = build_argument_parser()
    parsed_arguments = parser.parse_args(arguments)

    analyses = analyze_files(
        dataset_path=parsed_arguments.dataset,
        mod_text_path=parsed_arguments.mod_text,
        unique_lua_path=parsed_arguments.unique_lua,
    )

    print(format_analysis_report(analyses))

    if parsed_arguments.write:
        replacement_matches = tuple(
            match
            for analysis in analyses
            for match in analysis.mod_matches
            if match.status is ModMatchStatus.REPLACEMENT
        )

        if replacement_matches:
            write_mod_matches_to_file(
                parsed_arguments.unique_lua,
                replacement_matches,
            )

            replacement_word = (
                "replacement"
                if len(replacement_matches) == 1
                else "replacements"
            )
            print(
                f"Wrote {len(replacement_matches)} "
                f"{replacement_word} to "
                f"{parsed_arguments.unique_lua}"
            )
        else:
            print("No replacements to write.")

    return 0