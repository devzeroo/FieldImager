import re
from pathlib import Path

import pytest

from fieldimager.core.config import (
    Config,
    TargetConfig,
    label_fits,
    load_config,
    parse_config,
    parse_size,
)
from fieldimager.core.errors import ConfigError

ROOT = Path(__file__).resolve().parents[2]


def test_shipped_default_file_matches_code_defaults():
    assert load_config(ROOT / "system" / "fieldimager.toml.default") == Config()


def test_sdd_section_7_example_matches_code_defaults():
    text = (ROOT / "docs" / "SDD.md").read_text(encoding="utf-8")
    section = text.split("## 7. Configuration and storage", 1)[1]
    block = re.search(r"```toml\n(.*?)```", section, re.DOTALL).group(1)
    assert parse_config(block) == Config()


def test_empty_file_gives_defaults():
    assert parse_config("") == Config()


def test_values_are_read():
    config = parse_config(
        """
        [target]
        authorized_label = "EVIDENCE"
        allowed_filesystems = ["ext4"]
        [imaging]
        e01_segment_size = "640MiB"
        e01_compression = "none"
        [ui]
        language = "pt_BR"
        scale = 1.5
        """
    )
    assert config.target.authorized_label == "EVIDENCE"
    assert config.target.allowed_filesystems == ("ext4",)
    assert config.imaging.e01_segment_bytes == 640 << 20
    assert config.ui.language == "pt_BR"
    assert config.ui.scale == 1.5


def test_integer_scale_is_accepted():
    assert parse_config("[ui]\nscale = 1").ui.scale == 1.0


@pytest.mark.req("FR-006")
def test_label_length_limits():
    assert label_fits("TargetMedia", "exfat") and label_fits("TargetMedia", "ext4")
    assert label_fits("A" * 11, "exfat") and not label_fits("A" * 12, "exfat")
    assert label_fits("A" * 16, "ext4") and not label_fits("A" * 17, "ext4")
    assert not label_fits("Ç" * 9, "ext4")  # 18 bytes in UTF-8


@pytest.mark.req("FR-006")
def test_old_label_cannot_be_used_with_exfat():
    with pytest.raises(ConfigError, match="longer than exfat allows"):
        parse_config('[target]\nauthorized_label = "DestinoForenseRW"')
    config = parse_config(
        '[target]\nauthorized_label = "DestinoForenseRW"\nallowed_filesystems = ["ext4"]'
    )
    assert config.target.authorized_label == "DestinoForenseRW"


@pytest.mark.req("FR-006B")
@pytest.mark.parametrize("fs", ["vfat", "ntfs", "btrfs"])
def test_unsupported_filesystems_are_rejected(fs):
    with pytest.raises(ConfigError, match="not supported"):
        parse_config(f'[target]\nallowed_filesystems = ["{fs}"]')


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("this is = = not toml", "invalid TOML"),
        ("[network]\nenabled = true", "unknown section"),
        ("target = 1", "must be a table"),
        ("[target]\nlabel = 'x'", "unknown key"),
        ("[target]\nauthorized_label = ''", "non-empty"),
        ("[target]\nauthorized_label = ' FI'", "outer spaces"),
        ('[target]\nauthorized_label = "FI\\tX"', "printable"),
        ("[target]\nauthorized_label = 5", "must be a string"),
        ("[target]\nallowed_filesystems = []", "at least one"),
        ("[target]\nallowed_filesystems = 'ext4'", "list of strings"),
        ("[target]\nallowed_filesystems = ['ext4', 'ext4']", "duplicates"),
        ("[target]\nmin_free_margin_mib = -1", "between"),
        ("[target]\nmin_free_margin_mib = true", "integer"),
        ("[target]\nmin_free_margin_mib = 1.5", "integer"),
        ("[monitor]\ninterval_acquiring_s = 0", "between"),
        ("[monitor]\ninterval_idle_s = 61", "between"),
        ("[monitor]\nsummary_every_s = 5", "between"),
        ("[imaging]\nblock_size_mib = 3", "block_size_mib"),
        ("[imaging]\nbad_sector_limit = -1", "between"),
        ("[imaging]\ne01_segment_size = '2GB'", "e01_segment_size"),
        ("[imaging]\ne01_segment_size = '1MiB'", "between 640MiB"),
        ("[imaging]\ne01_compression = 'zstd'", "e01_compression"),
        ("[ui]\nlanguage = 'fr'", "ui.language"),
        ("[ui]\nscale = 2.0", "ui.scale"),
        ("[ui]\nscale = 'big'", "ui.scale"),
        ("[ui]\nscale = true", "ui.scale"),
    ],
)
def test_invalid_settings_are_rejected(text, match):
    with pytest.raises(ConfigError, match=match):
        parse_config(text)


def test_load_config_errors(tmp_path):
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "absent.toml")
    bad = tmp_path / "bad.toml"
    bad.write_bytes(b"\xff\xfe")
    with pytest.raises(ConfigError, match="UTF-8"):
        load_config(bad)


def test_parse_size():
    assert parse_size("2GiB") == 2 << 30
    with pytest.raises(ValueError):
        parse_size("0GiB")


def test_config_is_immutable():
    with pytest.raises(AttributeError):
        TargetConfig().authorized_label = "X"  # type: ignore[misc]
