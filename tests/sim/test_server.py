"""Socket protocol between the UI and the daemon (SDD 10)."""

import asyncio
import json
import os

import pytest

from fieldimager.core import protocol as p
from fieldimager.daemon.server import Server

from .harness import Harness, run

pytestmark = pytest.mark.req("ADR-007", "SR-013")


async def serve(tmp_path, allowed=None):
    h = Harness(tmp_path)
    server = Server(tmp_path / "s" / "control.sock", allowed or {os.getuid()})
    h.controller._publish_fn = server.broadcast
    server.controller = h.controller
    await server.start()
    await h.start()
    return h, server


async def read_until(reader, pred, limit=200):
    for _ in range(limit):
        msg = json.loads(await asyncio.wait_for(reader.readline(), 5))
        if pred(msg):
            return msg
    raise AssertionError("message not received")


def test_hello_commands_and_events(tmp_path):
    async def main():
        h, server = await serve(tmp_path)
        reader, writer = await asyncio.open_unix_connection(str(server.path), limit=p.MAX_MESSAGE)
        assert oct(os.stat(server.path).st_mode & 0o777) == "0o660"
        writer.write(p.command(1, "hello"))
        hello = await read_until(reader, lambda m: m.get("id") == 1)
        assert hello["ok"] and hello["data"]["state"]["state"] == "PRECHECK"
        assert hello["data"]["meta"]["sim"] is True

        writer.write(p.command(2, "confirm_clock", {"confirmed": True}))
        event = await read_until(reader, lambda m: m.get("topic") == "state")
        assert event["data"]["state"] == "WAIT_SOURCE"
        result = await read_until(reader, lambda m: m.get("id") == 2)
        assert result["ok"]

        writer.write(p.command(3, "start_acquisition"))
        err = await read_until(reader, lambda m: m.get("id") == 3)
        assert err["error"]["code"] == "INVALID_STATE"

        writer.write(b'{"v":2,"type":"cmd","id":4,"cmd":"hello"}\n')
        err = await read_until(reader, lambda m: m.get("id") == 4)
        assert err["error"]["code"] == "PROTOCOL_VERSION"

        writer.write(b"not json\n")
        err = await read_until(reader, lambda m: m.get("type") == "result")
        assert err["error"]["code"] == "BAD_MESSAGE"

        writer.write(b"x" * (p.MAX_MESSAGE + 10) + b"\n")
        err = await read_until(reader, lambda m: m.get("type") == "result")
        assert err["error"]["code"] == "TOO_LARGE"
        writer.close()
        await h.stop()
        await server.close()
        assert not server.path.exists()

    run(main())


def test_unknown_peer_is_refused(tmp_path):
    async def main():
        h, server = await serve(tmp_path, allowed={os.getuid() + 12345})
        reader, writer = await asyncio.open_unix_connection(str(server.path))
        msg = json.loads(await asyncio.wait_for(reader.readline(), 5))
        assert msg["error"]["code"] == "DENIED"
        assert await reader.readline() == b""
        writer.close()
        await writer.wait_closed()
        await h.stop()
        await server.close()

    run(main())


def test_internal_errors_do_not_leak_details(tmp_path):
    async def main():
        h, server = await serve(tmp_path)

        async def boom(**_):
            raise RuntimeError("secret detail")

        h.controller.commands["hello"] = (None, boom)
        reader, writer = await asyncio.open_unix_connection(str(server.path))
        writer.write(p.command(9, "hello"))
        msg = await read_until(reader, lambda m: m.get("id") == 9)
        assert msg["error"]["code"] == "INTERNAL"
        assert "secret" not in msg["error"]["message"]
        writer.close()
        await h.stop()
        await server.close()

    run(main())
