"""Unix socket server for the UI (SDD 10.1).

- ``SOCK_STREAM`` socket, mode ``0660``, group ``fieldimager`` when run as root;
- peers are checked with ``SO_PEERCRED``: only the allowed UIDs may connect;
- JSON lines, 64 KiB at most (``fieldimager.core.protocol``);
- every topic published by the controller is pushed to every client.
"""

from __future__ import annotations

import asyncio
import contextlib
import grp
import logging
import os
import socket
import struct
from pathlib import Path
from typing import Any

from fieldimager.core import protocol as p

log = logging.getLogger("fieldimagerd.server")

#: A client whose unsent data grows beyond this is too slow and is dropped.
MAX_BUFFER = 4 * 1024 * 1024


def peer_uid(sock: socket.socket) -> int:
    creds = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    _pid, uid, _gid = struct.unpack("3i", creds)
    return uid


class Server:
    def __init__(self, path: Path, allowed_uids: set[int]) -> None:
        self.path = Path(path)
        self.allowed_uids = set(allowed_uids)
        self.controller: Any = None
        self._clients: set[asyncio.StreamWriter] = set()
        self._server: asyncio.base_events.Server | None = None

    async def start(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(FileNotFoundError):
            self.path.unlink()
        self._server = await asyncio.start_unix_server(
            self._client, path=str(self.path), limit=p.MAX_MESSAGE + 1
        )
        os.chmod(self.path, 0o660)
        if os.geteuid() == 0:
            with contextlib.suppress(KeyError):
                os.chown(self.path, 0, grp.getgrnam("fieldimager").gr_gid)

    async def close(self) -> None:
        if self._server:
            self._server.close()
        # Close the clients first: since Python 3.12 wait_closed() waits for them.
        for writer in list(self._clients):
            writer.close()
        if self._server:
            await self._server.wait_closed()
        with contextlib.suppress(FileNotFoundError):
            self.path.unlink()

    def broadcast(self, topic: str, data: Any) -> None:
        try:
            message = p.event(topic, data)
        except p.ProtocolError:
            log.error("topic %s too large to publish", topic)
            return
        for writer in list(self._clients):
            transport = writer.transport
            if transport.is_closing() or transport.get_write_buffer_size() > MAX_BUFFER:
                self._drop(writer)
                continue
            writer.write(message)

    def _drop(self, writer: asyncio.StreamWriter) -> None:
        self._clients.discard(writer)
        writer.close()

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        sock = writer.get_extra_info("socket")
        uid = peer_uid(sock)
        if uid not in self.allowed_uids:
            log.warning("refused connection from uid %s", uid)
            writer.write(p.result_error(None, p.ErrorCode.DENIED, "peer not allowed"))
            with contextlib.suppress(ConnectionError):
                await writer.drain()
            writer.close()
            return
        self._clients.add(writer)
        try:
            while True:
                try:
                    line = await reader.readline()
                except (asyncio.LimitOverrunError, ValueError):
                    writer.write(
                        p.result_error(
                            None,
                            p.ErrorCode.TOO_LARGE,
                            f"messages are limited to {p.MAX_MESSAGE} bytes",
                        )
                    )
                    break
                if not line:
                    break
                writer.write(await self._dispatch(line))
                await writer.drain()
        except ConnectionError:
            pass
        finally:
            self._clients.discard(writer)
            writer.close()
            if self.controller is not None:
                with contextlib.suppress(Exception):
                    await self.controller.client_disconnected()

    async def _dispatch(self, line: bytes) -> bytes:
        msg_id = None
        try:
            command = p.parse_command(p.decode(line))
            msg_id = command.id
            data = await self.controller.handle(command.cmd, command.args)
            return p.result_ok(command.id, data)
        except p.ProtocolError as exc:
            return p.result_error(exc.msg_id, exc.code, exc.message)
        except p.CommandError as exc:
            return p.result_error(msg_id, exc.code, exc.message, exc.data)
        except Exception:
            log.exception("command failed")
            return p.result_error(
                msg_id, p.ErrorCode.INTERNAL, "internal error, see the daemon log"
            )
