"""Raspberry Pi 5 power, temperature and fan (SDD FR-020, CHK-012, CHK-013)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

from fieldimager.core.model import HealthSample
from fieldimager.core.paths import HostPaths

VCGENCMD = "/usr/bin/vcgencmd"

UNDERVOLTAGE_NOW = 1 << 0
THROTTLED_NOW = 1 << 2
UNDERVOLTAGE_SEEN = 1 << 16
THROTTLED_SEEN = 1 << 18
FAN_ON_BELOW_C = 50.0  # the Pi 5 fan curve starts at 50 °C; a still fan below that is normal


def vcgencmd(*args: str) -> str:
    try:
        out = subprocess.run(  # noqa: S603 - fixed binary, list arguments
            [VCGENCMD, *args], capture_output=True, text=True, timeout=5, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


@dataclass(frozen=True)
class PowerInfo:
    throttled: int  # get_throttled bit field, -1 when unknown
    max_current_ma: int  # from the device tree, 0 when unknown
    usb_max_current_forced: bool

    @property
    def five_amp(self) -> bool:
        return self.max_current_ma >= 5000

    @property
    def undervoltage(self) -> bool:
        return self.throttled > 0 and bool(self.throttled & UNDERVOLTAGE_NOW)

    @property
    def throttled_now(self) -> bool:
        return self.throttled > 0 and bool(self.throttled & THROTTLED_NOW)

    @property
    def undervoltage_seen(self) -> bool:
        return self.throttled > 0 and bool(self.throttled & UNDERVOLTAGE_SEEN)

    def supply_text(self) -> str:
        if self.max_current_ma:
            return f"{self.max_current_ma / 1000:g} A"
        return "unknown"


class PiHealth:
    def __init__(self, paths: HostPaths, run=vcgencmd) -> None:
        self.paths = paths
        self.run = run

    def temperature_c(self) -> float:
        try:
            raw = (self.paths.sys / "class/thermal/thermal_zone0/temp").read_text()
            return int(raw.strip()) / 1000
        except (OSError, ValueError):
            return 0.0

    def power(self) -> PowerInfo:
        text = self.run("get_throttled")  # throttled=0x50000
        try:
            throttled = int(text.split("=", 1)[1], 16) if "=" in text else -1
        except ValueError:
            throttled = -1
        forced = self.run("get_config", "usb_max_current_enable").endswith("=1")
        max_current = 0
        node = self.paths.proc / "device-tree/chosen/power/max_current"
        try:
            raw = node.read_bytes()
            if len(raw) == 4:
                max_current = int.from_bytes(raw, "big")
        except OSError:
            pass
        return PowerInfo(throttled, max_current, forced)

    def fan_rpm(self) -> int | None:
        """Active Cooler speed, or ``None`` when the fan driver is not there."""
        base = self.paths.sys / "devices/platform/cooling_fan/hwmon"
        try:
            for hwmon in base.iterdir():
                value = (hwmon / "fan1_input").read_text().strip()
                return int(value)
        except (OSError, ValueError):
            return None
        return None

    def fan_ok(self, temp_c: float) -> bool:
        rpm = self.fan_rpm()
        return bool(rpm) or temp_c < FAN_ON_BELOW_C

    def sample(self) -> HealthSample:
        temp = self.temperature_c()
        power = self.power()
        return HealthSample(
            temp_c=temp,
            undervoltage=power.undervoltage,
            throttled=power.throttled_now,
            supply=power.supply_text(),
            fan=self.fan_ok(temp),
        )
