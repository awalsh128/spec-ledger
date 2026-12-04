"""The configuration file: which specs to read and where the code they describe lives."""

from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML, YAMLError

CONFIG_NAME = "spec-ledger.yaml"


class ConfigError(Exception):
    """The configuration file is missing or invalid."""


@dataclass(frozen=True)
class Limits:
    case_seconds: int = 5
    process_seconds: int = 60
    memory_mb: int = 512


@dataclass(frozen=True)
class Config:
    specs: tuple[str, ...]
    source_roots: tuple[str, ...]
    limits: Limits


def load_config(root: Path) -> Config:
    path = root / CONFIG_NAME
    try:
        document = YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, YAMLError) as error:
        raise ConfigError(f"{path}: cannot be read: {error}") from error
    if not isinstance(document, dict):
        raise ConfigError(f"{path}: expected a mapping")
    unknown = document.keys() - {"specs", "source_roots", "limits"}
    if unknown:
        raise ConfigError(f"{path}: unknown key {', '.join(sorted(map(str, unknown)))}")

    limits = document.get("limits", {})
    known_limits = Limits.__dataclass_fields__
    if not isinstance(limits, dict) or any(
        name not in known_limits or type(value) is not int or value < 1 for name, value in limits.items()
    ):
        raise ConfigError(f"{path}: limits: expected whole numbers for {', '.join(known_limits)}")

    return Config(
        specs=_paths(document, "specs", path),
        source_roots=_paths(document, "source_roots", path),
        limits=Limits(**limits),
    )


def _paths(document: dict, key: str, path: Path) -> tuple[str, ...]:
    value = document.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{path}: {key}: expected a list of paths")
    return tuple(value)
