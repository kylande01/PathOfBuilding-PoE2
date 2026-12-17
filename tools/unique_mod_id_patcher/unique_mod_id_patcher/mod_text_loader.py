import re
from pathlib import Path

from .models import ModCatalog


ENTRY_PATTERN = re.compile(
    r'^\s*\["(?P<mod_id>[^"]+)"\]\s*=\s*\{\s*'
    r'(?:type\s*=\s*"[^"]+"\s*,\s*)?'
    r'affix\s*=\s*"[^"]*"\s*'
    r'(?P<stat_section>.*?),\s*statOrder\s*='
)
ENTRY_PREFIX_PATTERN = re.compile(r'^\s*\["')

STAT_TEXT_PATTERN = re.compile(r'"([^"]*)"')

MOD_TAGS_PATTERN = re.compile(
    r'\bmodTags\s*=\s*\{(?P<tags>[^}]*)\}'
)

def _load_mod_file(path: Path) -> ModCatalog:
    mod_texts: dict[str, tuple[str, ...]] = {}
    desecrated_ids: set[str] = set()

    with path.open("r", encoding="utf-8") as input_file:
        for line_number, line in enumerate(input_file, start=1):
            entry_match = ENTRY_PATTERN.match(line)

            if entry_match is None:
                if ENTRY_PREFIX_PATTERN.match(line):
                    raise ValueError(
                        f"Malformed mod entry on line {line_number}"
                    )
                continue

            mod_id = entry_match.group("mod_id")
            stat_section = entry_match.group("stat_section")

            if mod_id in mod_texts:
                raise ValueError(f"Duplicate mod ID: {mod_id}")

            mod_texts[mod_id] = tuple(
                STAT_TEXT_PATTERN.findall(stat_section)
            )

            tags_match = MOD_TAGS_PATTERN.search(
                line,
                entry_match.end(),
            )

            if tags_match:
                tags = STAT_TEXT_PATTERN.findall(
                    tags_match.group("tags")
                )

                if "unveiled_mod" in tags:
                    desecrated_ids.add(mod_id)
    if not mod_texts:
        raise ValueError("No mod entries found")

    return ModCatalog(
        mod_texts,
        frozenset(desecrated_ids),
    )

def load_mod_texts(
        path: Path,
) -> dict[str, tuple[str, ...]]:
    return _load_mod_file(path).texts

def load_mod_catalog(path: Path) -> ModCatalog:
    primary = _load_mod_file(path)
    veiled_path = path.with_name("ModVeiled.lua")

    if not veiled_path.is_file() or veiled_path == path:
        return primary

    veiled = _load_mod_file(veiled_path)

    fallback_ids = veiled.desecrated_ids.difference(
        primary.texts
    )

    return ModCatalog(
        texts=veiled.texts | primary.texts,
        desecrated_ids=primary.desecrated_ids | fallback_ids,
    )