#!/usr/bin/env python3
"""Minimal SOCKS5 CONNECT proxy (no auth) for the Zapret-in-Docker sidecar.

Listens inside the container and sends all outbound TCP through the container's
network namespace, where nfqws2 + nftables apply the Flowseal strategy.
The host only sees 127.0.0.1:1080 (published by docker-compose).
"""
import asyncio
import contextlib
import os
import socket

HOST = os.environ.get("SOCKS_HOST", "0.0.0.0")
PORT = int(os.environ.get("SOCKS_PORT", "1080"))
CONNECT_TIMEOUT = float(os.environ.get("SOCKS_CONNECT_TIMEOUT", "30"))


def set_nodelay(writer):
    sock = writer.get_extra_info("socket")
    if sock is not None:
        with contextlib.suppress(OSError):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


async def relay(reader, writer):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError, asyncio.CancelledError):
        pass
    finally:
        with contextlib.suppress(Exception):
            if writer.can_write_eof():
                writer.write_eof()


async def handle(client_reader, client_writer):
    upstream_writer = None
    try:
        header = await asyncio.wait_for(client_reader.readexactly(2), 15)
        if header[0] != 5:
            return
        methods = await client_reader.readexactly(header[1])
        if 0 not in methods:
            client_writer.write(b"\x05\xff")
            await client_writer.drain()
            return
        client_writer.write(b"\x05\x00")
        await client_writer.drain()

        request = await asyncio.wait_for(client_reader.readexactly(4), 15)
        if request[0] != 5 or request[1] != 1:  # only CONNECT
            client_writer.write(b"\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00")
            await client_writer.drain()
            return

        atyp = request[3]
        if atyp == 1:
            host = socket.inet_ntoa(await client_reader.readexactly(4))
        elif atyp == 3:
            length = (await client_reader.readexactly(1))[0]
            host = (await client_reader.readexactly(length)).decode("utf-8", "replace")
        elif atyp == 4:
            host = socket.inet_ntop(socket.AF_INET6, await client_reader.readexactly(16))
        else:
            client_writer.write(b"\x05\x08\x00\x01\x00\x00\x00\x00\x00\x00")
            await client_writer.drain()
            return

        port = int.from_bytes(await client_reader.readexactly(2), "big")
        try:
            upstream_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection(host, port), timeout=CONNECT_TIMEOUT)
        except Exception:
            client_writer.write(b"\x05\x05\x00\x01\x00\x00\x00\x00\x00\x00")
            await client_writer.drain()
            return

        set_nodelay(upstream_writer)
        client_writer.write(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
        await client_writer.drain()

        await asyncio.gather(
            relay(client_reader, upstream_writer),
            relay(upstream_reader, client_writer),
        )
    except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError, OSError):
        pass
    except Exception as exc:  # noqa: BLE001
        print(f"[socks5] error: {type(exc).__name__}: {exc}", flush=True)
    finally:
        if upstream_writer is not None:
            with contextlib.suppress(Exception):
                upstream_writer.close()
        with contextlib.suppress(Exception):
            client_writer.close()
            await client_writer.wait_closed()


async def main():
    server = await asyncio.start_server(handle, HOST, PORT)
    addresses = ", ".join(str(sock.getsockname()) for sock in server.sockets)
    print(f"[socks5] listening on {addresses}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
