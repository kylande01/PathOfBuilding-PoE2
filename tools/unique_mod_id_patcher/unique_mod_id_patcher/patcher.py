import os
import re
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile

from .models import (
    ModMatch,
    ModMatchStatus,
    ModOccurrence,
    UniqueBlock,
)


MOD_ID_PATTERN = re.compile(r"[A-Za-z0-9_]+")

def replace_mod_id_in_line(
        line: str,
        occurrence: ModOccurrence,
        replacement_id: str,
) -> str:
    if MOD_ID_PATTERN.fullmatch(replacement_id) is None:
        raise ValueError("Replacement ID is malformed")

    if line != occurrence.raw_line:
        raise ValueError("Source line changed after analysis")

    observed_mod_id = line[
        occurrence.id_start_index:occurrence.id_end_index
    ]

    if observed_mod_id != occurrence.mod_id:
        raise ValueError(
            "ID span does not match the parsed mod ID"
        )

    return (
        line[:occurrence.id_start_index]
        + replacement_id
        + line[occurrence.id_end_index:]
    )


def apply_mod_match_to_line(
        line: str,
        match: ModMatch,
) -> str:
    if match.status is not ModMatchStatus.REPLACEMENT:
        raise ValueError("Mod match is not a replacement")

    if len(match.candidate_ids) != 1:
        raise ValueError(
            "Replacement match must have exactly one candidate ID"
        )

    return replace_mod_id_in_line(
        line,
        match.occurrence,
        match.candidate_ids[0],
    )


def apply_mod_match_to_text(
        source_text: str,
        match: ModMatch,
) -> str:
    lines = source_text.splitlines(keepends=True)
    line_index = match.occurrence.line_number - 1

    if line_index < 0 or line_index >= len(lines):
        raise ValueError(
            "Mod occurrence line number is outside the source text"
        )

    source_line = lines[line_index]

    if source_line.endswith("\r\n"):
        line_body = source_line[:-2]
        line_ending = "\r\n"
    elif source_line.endswith("\n") or source_line.endswith("\r"):
        line_body = source_line[:-1]
        line_ending = source_line[-1:]
    else:
        line_body = source_line
        line_ending = ""

    patched_line = apply_mod_match_to_line(
        line_body,
        match,
    )
    lines[line_index] = patched_line + line_ending

    return "".join(lines)


def apply_mod_matches_to_text(
        source_text: str,
        matches: tuple[ModMatch, ...],
) -> str:
    target_line_numbers = tuple(
        match.occurrence.line_number
        for match in matches
    )

    if len(set(target_line_numbers)) != len(target_line_numbers):
        raise ValueError(
            "Batch contains multiple replacements for the same line"
        )

    patched_text = source_text

    for match in matches:
        patched_text = apply_mod_match_to_text(
            patched_text,
            match,
        )

    return patched_text

def apply_version_preview_to_text(
    source_text: str,
    block: UniqueBlock,
    preview: tuple[str, ...],
) -> str:
    lines = source_text.splitlines(keepends=True)
    start = block.start_line - 1
    end = start + len(block.lines)

    if (
        start < 1 or end >= len(lines)
        or lines[start - 1].strip() not in ("[[", "]],[[")
        or lines[end].strip() not in ("]],[[", "]],", "]]", "]],}")
    ):
        raise ValueError("Invalid unique block boundaries")

    if len(block.lines) < 2 or len(preview) < 3 or preview[:2] != block.lines[:2]:
        raise ValueError("Invalid preview identity")

    if any("\n" in line or "\r" in line or "]]" in line for line in preview):
        raise ValueError("Invalid preview line")

    ending = lines[start].removeprefix(block.lines[0])

    if ending not in ("\n", "\r\n", "\r") or lines[start:end] != [
        line + ending for line in block.lines
    ]:
        raise ValueError("Source block changed or has mixed line endings")

    lines[start:end] = [line + ending for line in preview]

    return "".join(lines)

def apply_version_previews_to_text(
    source_text: str,
    previews: tuple[tuple[UniqueBlock, tuple[str, ...]], ...],
) -> str:
    if len({block.source_path for block, _ in previews}) > 1:
        raise ValueError("Batch must use one source file")

    ordered = sorted(
        previews,
        key=lambda entry: entry[0].start_line,
        reverse=True,
    )

    next_start: int | None = None

    for block, preview in ordered:
        if next_start is not None and block.start_line + len(block.lines) >= next_start:
            raise ValueError("Version blocks overlap or lack a separator")

        source_text = apply_version_preview_to_text(source_text, block, preview)
        next_start = block.start_line

    return source_text

def write_mod_matches_to_file(
        path: Path,
        matches: tuple[ModMatch, ...],
) -> str:
    with path.open(
        "r",
        encoding="utf-8",
        newline="",
    ) as source_file:
        source_text = source_file.read()

    patched_text = apply_mod_matches_to_text(
        source_text,
        matches,
    )
    return _write_patched_text(path, source_text, patched_text)

def write_version_previews_to_file(
        path: Path,
        previews: tuple[tuple[UniqueBlock, tuple[str, ...]], ...],
) -> str:
    if any(block.source_path != path for block, _ in previews):
        raise ValueError("Preview belongs to a different source file")

    source_text = path.read_bytes().decode("utf-8")
    patched_text = apply_version_previews_to_text(source_text, previews)

    return _write_patched_text(path, source_text, patched_text)

def _write_patched_text(
        path: Path,
        source_text: str,
        patched_text: str,
) -> str:
    if patched_text == source_text:
        return source_text

    temporary_path: Path | None = None

    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix="tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(patched_text)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        with temporary_path.open(
            "r",
            encoding="utf-8",
            newline="",
        ) as verification_file:
            if verification_file.read() != patched_text:
                raise OSError(
                    "Temporary patch file failed verification"
                )

        shutil.copymode(path, temporary_path)
        if path.read_bytes() != source_text.encode("utf-8"):
            raise ValueError("Source file changed during write")
        os.replace(temporary_path, path)

    except BaseException:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise

    return patched_text


VersionEdit = tuple[UniqueBlock, tuple[str, ...]]


def write_version_batch(
        previews: tuple[VersionEdit, ...],
        backup_dir: Path,
) -> tuple[Path, ...]:
    groups: dict[Path, list[VersionEdit]] = {}

    for block, preview in previews:
        path = block.source_path

        if path is None or path.is_symlink() or path.suffix.lower() != ".lua":
            raise ValueError("Invalid Lua source path")

        groups.setdefault(path, []).append((block, preview))

    if len({path.parent for path in groups}) > 1:
        raise ValueError("Use one unique export directory per batch")

    # Validate files before writing
    plans: dict[Path, tuple[str, str]] = {}

    for path, edits in groups.items():
        original = path.read_bytes().decode("utf-8")
        updated = apply_version_previews_to_text(original, tuple(edits))

        if updated != original:
            plans[path] = (original, updated)

    if not plans:
        return ()

    # Create and verify backups
    backup_dir.mkdir()

    for path, (original, _) in plans.items():
        backup = backup_dir / path.name
        raw = original.encode("utf-8")

        with backup.open("xb") as output:
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())

        if backup.read_bytes() != raw:
            raise OSError(f"Backup verification failed: {backup}")

    # Apply validated changes
    written: list[Path] = []

    try:
        for path, (original, updated) in plans.items():
            _write_patched_text(path, original, updated)
            written.append(path)

    except (OSError, ValueError) as error:
        failed: list[str] = []

        for path in reversed(written):
            original, updated = plans[path]

            try:
                _write_patched_text(path, updated, original)
            except (OSError, ValueError):
                failed.append(path.name)

        if failed:
            raise RuntimeError(
                f"Rollback incomplete for {failed}. Backups in {backup_dir}"
            ) from error

        raise

    return tuple(written)