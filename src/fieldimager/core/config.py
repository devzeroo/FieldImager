"""General settings in ``/etc/fieldimager/fieldimager.toml`` (SDD 7).

The loader is strict: unknown sections or keys, wrong types and out-of-range
values raise ``ConfigError``. A typo must never silently fall back to a
default (fail closed, SDD P-1).
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from fieldimager.core.errors import ConfigError

DEFAULT_PATH = Path("/etc/fieldimager/fieldimager.toml")

#: File systems FieldImager can write images to (SDD FR-006B).
SUPPORTED_FILESYSTEMS = ("exfat", "ext4")

#: Longest volume label each file system can store.
#: exFAT stores up to 11 UTF-16 code units; ext4 up to 16 bytes.
LABEL_LIMITS = {"exfat": ("utf-16", 11), "ext4": ("bytes", 16)}

LANGUAGES = ("en", "pt_BR")
SCALES = (1.0, 1.5)
MAX_OPERATORS = 20
COMPRESSIONS = ("none", "deflate:fast", "deflate:best")

_SIZE_RE = re.compile(r"^([1-9][0-9]*)(MiB|GiB)$")


def label_fits(label: str, filesystem: str) -> bool:
    """Whether ``label`` can be stored as a volume label on ``filesystem``."""
    unit, limit = LABEL_LIMITS[filesystem]
    if unit == "utf-16":
        return len(label.encode("utf-16-le")) // 2 <= limit
    return len(label.encode("utf-8")) <= limit


def parse_size(text: str) -> int:
    """Parse ``"2GiB"`` or ``"640MiB"`` into bytes."""
    match = _SIZE_RE.match(text)
    if not match:
        raise ValueError(f"size must look like '2GiB' or '640MiB', got {text!r}")
    number, unit = int(match.group(1)), match.group(2)
    return number * (1 << 30 if unit == "GiB" else 1 << 20)


@dataclass(frozen=True)
class TargetConfig:
    authorized_label: str = "TargetMedia"
    allowed_filesystems: tuple[str, ...] = ("exfat", "ext4")
    min_free_margin_mib: int = 64

    def validate(self) -> None:
        label = self.authorized_label
        if not label or label != label.strip():
            raise ConfigError("target.authorized_label must be non-empty, without outer spaces")
        if not label.isprintable():
            raise ConfigError("target.authorized_label must be printable")
        if not self.allowed_filesystems:
            raise ConfigError("target.allowed_filesystems must list at least one file system")
        for fs in self.allowed_filesystems:
            if fs not in SUPPORTED_FILESYSTEMS:
                raise ConfigError(
                    f"target.allowed_filesystems: {fs!r} is not supported "
                    f"(use {', '.join(SUPPORTED_FILESYSTEMS)})"
                )
            if not label_fits(label, fs):
                _, limit = LABEL_LIMITS[fs]
                raise ConfigError(
                    f"target.authorized_label {label!r} is longer than {fs} allows "
                    f"({limit} characters), so no {fs} TARGET could ever be authorized"
                )
        if len(set(self.allowed_filesystems)) != len(self.allowed_filesystems):
            raise ConfigError("target.allowed_filesystems has duplicates")
        _check_range("target.min_free_margin_mib", self.min_free_margin_mib, 0, 1 << 20)


@dataclass(frozen=True)
class MonitorConfig:
    interval_idle_s: int = 5
    interval_acquiring_s: int = 2
    summary_every_s: int = 60

    def validate(self) -> None:
        _check_range("monitor.interval_idle_s", self.interval_idle_s, 1, 60)
        _check_range("monitor.interval_acquiring_s", self.interval_acquiring_s, 1, 10)
        _check_range("monitor.summary_every_s", self.summary_every_s, 10, 3600)


@dataclass(frozen=True)
class ImagingConfig:
    block_size_mib: int = 4
    bad_sector_limit: int = 4096
    e01_segment_size: str = "2GiB"
    e01_compression: str = "deflate:fast"

    def validate(self) -> None:
        if self.block_size_mib not in (1, 2, 4, 8, 16):
            raise ConfigError("imaging.block_size_mib must be 1, 2, 4, 8 or 16")
        _check_range("imaging.bad_sector_limit", self.bad_sector_limit, 0, 1 << 32)
        try:
            size = parse_size(self.e01_segment_size)
        except ValueError as exc:
            raise ConfigError(f"imaging.e01_segment_size: {exc}") from None
        if not (1 << 20) * 640 <= size <= 1 << 42:
            raise ConfigError("imaging.e01_segment_size must be between 640MiB and 4096GiB")
        if self.e01_compression not in COMPRESSIONS:
            raise ConfigError(f"imaging.e01_compression must be one of {', '.join(COMPRESSIONS)}")

    @property
    def e01_segment_bytes(self) -> int:
        return parse_size(self.e01_segment_size)


@dataclass(frozen=True)
class UiConfig:
    language: str = "en"
    scale: str | float = "auto"
    #: Saved operator names offered as chips on screen S4 (SDD 9.5).
    operators: tuple[str, ...] = ()

    def validate(self) -> None:
        if len(self.operators) > MAX_OPERATORS:
            raise ConfigError(f"ui.operators holds at most {MAX_OPERATORS} names")
        for name in self.operators:
            if not name.strip() or len(name) > 64 or not name.isprintable():
                raise ConfigError("ui.operators: names must be 1 to 64 printable characters")
        if self.language not in LANGUAGES:
            raise ConfigError(f"ui.language must be one of {', '.join(LANGUAGES)}")
        if self.scale != "auto" and self.scale not in SCALES:
            raise ConfigError('ui.scale must be "auto", 1.0 or 1.5')


@dataclass(frozen=True)
class Config:
    target: TargetConfig = field(default_factory=TargetConfig)
    monitor: MonitorConfig = field(default_factory=MonitorConfig)
    imaging: ImagingConfig = field(default_factory=ImagingConfig)
    ui: UiConfig = field(default_factory=UiConfig)

    def validate(self) -> None:
        for section in (self.target, self.monitor, self.imaging, self.ui):
            section.validate()


_SECTIONS = {f.name: f.default_factory for f in fields(Config)}  # type: ignore[misc]


def parse_config(text: str) -> Config:
    """Parse and validate the TOML text of ``fieldimager.toml``."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML: {exc}") from None

    unknown = set(raw) - set(_SECTIONS)
    if unknown:
        raise ConfigError(f"unknown section(s): {', '.join(sorted(unknown))}")

    sections: dict[str, Any] = {}
    for name, factory in _SECTIONS.items():
        values = raw.get(name, {})
        if not isinstance(values, dict):
            raise ConfigError(f"[{name}] must be a table")
        sections[name] = _build_section(name, factory, values)

    config = Config(**sections)
    config.validate()
    return config


def load_config(path: Path = DEFAULT_PATH) -> Config:
    """Read, parse and validate a configuration file."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc.strerror or exc}") from None
    except UnicodeDecodeError:
        raise ConfigError(f"{path} is not valid UTF-8") from None
    return parse_config(text)


def _build_section(name: str, factory: Any, values: dict[str, Any]) -> Any:
    defaults = factory()
    known = {f.name: f for f in fields(defaults)}
    unknown = set(values) - set(known)
    if unknown:
        raise ConfigError(f"unknown key(s) in [{name}]: {', '.join(sorted(unknown))}")

    kwargs: dict[str, Any] = {}
    for key, value in values.items():
        expected = getattr(defaults, key)
        kwargs[key] = _coerce(f"{name}.{key}", value, expected)
    return type(defaults)(**kwargs)


def _coerce(where: str, value: Any, default: Any) -> Any:
    # bool is a subclass of int; reject it explicitly for numeric settings.
    if isinstance(default, tuple):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ConfigError(f"{where} must be a list of strings")
        return tuple(value)
    if where == "ui.scale":
        if isinstance(value, bool) or not isinstance(value, str | int | float):
            raise ConfigError(f'{where} must be "auto" or a number')
        return float(value) if isinstance(value, int | float) else value
    if isinstance(default, int):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"{where} must be an integer")
        return value
    if isinstance(default, str):
        if not isinstance(value, str):
            raise ConfigError(f"{where} must be a string")
        return value
    raise ConfigError(f"{where}: unsupported setting type")  # pragma: no cover


def _check_range(where: str, value: int, low: int, high: int) -> None:
    if not low <= value <= high:
        raise ConfigError(f"{where} must be between {low} and {high}, got {value}")
