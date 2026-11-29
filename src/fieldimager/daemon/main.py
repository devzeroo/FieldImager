"""``fieldimagerd``: the FieldImager daemon (SDD 6.1).

fieldimagerd --sim sim/scenarios/happy_path.toml      # simulation, as a normal user
fieldimagerd                                          # on the device (M2+)
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import dataclasses
import logging
import os
import pwd
import signal
import sys
from collections.abc import Sequence
from pathlib import Path

from fieldimager import __version__
from fieldimager.core.clock import SystemClock
from fieldimager.core.config import DEFAULT_PATH, Config, load_config
from fieldimager.core.errors import ConfigError
from fieldimager.core.paths import default_socket
from fieldimager.core.pin import hash_pin
from fieldimager.daemon.controller import Controller
from fieldimager.daemon.server import Server

log = logging.getLogger("fieldimagerd")

REPO = Path(__file__).resolve().parents[3]
SCENARIOS = REPO / "sim" / "scenarios"
DEFAULT_SCENARIO = SCENARIOS / "happy_path.toml"
SIM_OPERATORS = ("D. Oliveira", "M. Souza", "R. Lima")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fieldimagerd", description=__doc__.split("\n")[1])
    parser.add_argument(
        "--sim",
        nargs="?",
        const=str(DEFAULT_SCENARIO),
        metavar="SCENARIO",
        help="run the simulation backend with a scenario file",
    )
    parser.add_argument("--socket", type=Path, help="control socket path")
    parser.add_argument("--state-dir", type=Path, help="internal storage for session logs")
    parser.add_argument("--config", type=Path, help="fieldimager.toml")
    parser.add_argument(
        "--allow-uid",
        type=int,
        action="append",
        default=[],
        help="extra UID allowed to connect (repeatable)",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.sim is None and os.environ.get("FIELDIMAGER_SIM") == "1":
        args.sim = os.environ.get("FIELDIMAGER_SCENARIO", str(DEFAULT_SCENARIO))
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return asyncio.run(run(args))
    except ConfigError as exc:
        print(f"fieldimagerd: {exc}", file=sys.stderr)
        return 2


async def run(args: argparse.Namespace) -> int:
    sim = args.sim is not None
    config = _config(args.config, sim)
    if not sim:
        print(
            "fieldimagerd: the hardware backend arrives in milestone M2; use --sim", file=sys.stderr
        )
        return 2

    from fieldimager.sim.backend import SimBackend
    from fieldimager.sim.scenario import load_scenario

    scenario = load_scenario(Path(args.sim))
    state_dir = args.state_dir or Path.home() / ".local" / "state" / "fieldimager-sim"
    backend = SimBackend(scenario, state_dir / "sim")
    allowed = {os.getuid(), 0, *args.allow_uid}
    with contextlib.suppress(KeyError):
        allowed.add(pwd.getpwnam("fieldimager").pw_uid)

    server = Server(args.socket or default_socket(sim), allowed)
    controller = Controller(
        backend,
        config,
        SystemClock(),
        state_dir,
        pin_hash=hash_pin(scenario.admin_pin),
        sim=backend,
        publish=server.broadcast,
    )
    server.controller = controller
    await server.start()
    log.info("simulation %r, socket %s, state %s", scenario.name, server.path, state_dir)
    await controller.start()

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    await stop.wait()
    log.info("stopping")
    await controller.stop("signal")
    await server.close()
    return 0


def _config(path: Path | None, sim: bool) -> Config:
    if path is not None:
        return load_config(path)
    if DEFAULT_PATH.exists() and not sim:
        return load_config(DEFAULT_PATH)
    if sim:
        return sim_config()
    return load_config(DEFAULT_PATH)


def sim_config() -> Config:
    """Defaults plus three saved operators, so S4 shows its chips in simulation."""
    base = Config()
    return dataclasses.replace(base, ui=dataclasses.replace(base.ui, operators=SIM_OPERATORS))


if __name__ == "__main__":
    sys.exit(main())
