from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class ExtractorSpec:
    name: str
    extract: Callable
    output_prefix: str
    columns: list[str]
    many: bool = False


@dataclass(frozen=True)
class SiteConfig:
    name: str
    raw_prefix: str
    extractors: list[ExtractorSpec]
    expand_url_entry: Callable
    column_aliases: dict[str, str] | None = None
    id_prefixes: dict[str, str] | None = None
