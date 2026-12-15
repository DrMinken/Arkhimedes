"""Minimal Source RCON client, enough to send ARK console commands such as Broadcast."""

import socket
import struct

AUTH, EXEC, AUTH_REPLY = 3, 2, 2


def _packet(request_id, kind, body):
    data = struct.pack("<ii", request_id, kind) + body.encode() + b"\0\0"
    return struct.pack("<i", len(data)) + data


def _exactly(sock, size):
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("RCON connection closed")
        data += chunk
    return data


def _read(sock):
    (size,) = struct.unpack("<i", _exactly(sock, 4))
    if not 10 <= size <= 1 << 20:
        raise ConnectionError("bad RCON packet")
    data = _exactly(sock, size)
    request_id, kind = struct.unpack("<ii", data[:8])
    return request_id, kind, data[8:-2].decode(errors="replace")


def command(port, password, text, host="127.0.0.1", timeout=5):
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(_packet(1, AUTH, password))
        while True:  # some servers send an empty response before the auth reply
            request_id, kind, _ = _read(sock)
            if kind == AUTH_REPLY:
                break
        if request_id == -1:
            raise PermissionError("RCON password rejected")
        sock.sendall(_packet(2, EXEC, text))
        return _read(sock)[2]
