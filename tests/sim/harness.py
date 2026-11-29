"""Drive a Controller with the simulation backend, without sockets or a UI."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fieldimager.core.clock import SystemClock
from fieldimager.core.config import Config
from fieldimager.core.pin import hash_pin
from fieldimager.core.protocol import CommandError
from fieldimager.core.states import State
from fieldimager.daemon.controller import Controller
from fieldimager.sim.backend import SimBackend
from fieldimager.sim.scenario import parse_scenario

ROOT = Path(__file__).resolve().parents[2]

SOURCE = {
    "id": "t7",
    "model": "Samsung Portable SSD T7",
    "serial": "S6WXNS0T123456A",
    "size": 500107862016,
    "partitions": [{"name": "sda1", "fs": "ntfs", "label": "Data", "size": 500106813440}],
}
TARGET = {
    "id": "passport",
    "model": "WD My Passport",
    "serial": "WX12A3456789",
    "size": 2000398934016,
    "free": 1820000000000,
    "partitions": [{"name": "sdb1", "fs": "exfat", "label": "TargetMedia", "size": 2000397885440}],
}
OPTIONS = {"case": "2026-0412", "evidence": "EV-03", "operator": "D. Oliveira"}


class Harness:
    def __init__(
        self,
        tmp: Path,
        scenario: dict[str, Any] | None = None,
        devices: list[dict[str, Any]] | None = None,
    ) -> None:
        head = {"name": "test", "time_scale": 1e6, **(scenario or {})}
        self.scenario = parse_scenario(
            {"scenario": head, "device": devices if devices is not None else [SOURCE, TARGET]}
        )
        self.tmp = tmp
        self.events: list[tuple[str, Any]] = []
        self.sim = SimBackend(self.scenario, tmp / "sim")
        self.controller = Controller(
            self.sim,
            Config(),
            SystemClock(),
            tmp / "state",
            pin_hash=hash_pin(self.scenario.admin_pin),
            sim=self.sim,
            publish=lambda topic, data: self.events.append((topic, data)),
        )

    @property
    def state(self) -> State:
        return self.controller.state

    async def start(self) -> None:
        await self.controller.start()

    async def stop(self) -> None:
        await self.controller.stop()

    async def cmd(self, name: str, **args: Any) -> Any:
        return await self.controller.handle(name, args)

    async def fails(self, name: str, **args: Any) -> CommandError:
        try:
            await self.cmd(name, **args)
        except CommandError as exc:
            return exc
        raise AssertionError(f"{name} did not fail")

    async def settle(self, state: State | None = None, timeout: float = 5.0) -> None:
        """Let queued device events and tasks run, optionally until ``state``."""
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while True:
            await asyncio.sleep(0.02)
            idle = self.sim.events.empty()
            if state is None and idle:
                await asyncio.sleep(0.05)
                return
            if state is not None and self.state is state:
                return
            if loop.time() > end:
                raise AssertionError(f"timeout: state is {self.state}, wanted {state}")

    async def plug(self, port: str, device: str, until: State | None = None) -> None:
        await self.cmd("sim_plug", port=port, device=device)
        await self.settle(until)

    async def unplug(self, port: str, until: State | None = None) -> None:
        await self.cmd("sim_unplug", port=port)
        await self.settle(until)

    async def to_wait_source(self) -> None:
        await self.start()
        assert self.state is State.PRECHECK
        await self.cmd("confirm_clock", confirmed=True)
        assert self.state is State.WAIT_SOURCE

    async def to_options(self) -> None:
        await self.to_wait_source()
        await self.plug("SOURCE", "t7", State.WAIT_TARGET)
        await self.plug("TARGET", "passport", State.ACQUISITION_OPTIONS)

    async def to_ready(self) -> None:
        await self.to_options()
        await self.cmd("set_options", **OPTIONS)
        await self.cmd("review")
        assert self.state is State.READY_TO_ACQUIRE

    def session_logs(self) -> list[Path]:
        return sorted((self.tmp / "state" / "sessions").glob("*/audit_log.jsonl"))

    def topics(self, topic: str) -> list[Any]:
        return [data for t, data in self.events if t == topic]


def run(coro):
    return asyncio.run(coro)
