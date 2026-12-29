# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""A Probe-owned stub adapter for the execution tests.

Usage: `python stub_adapter.py MODE [NAME=VALUE ...]`. The stub speaks
version 1 of the adapter protocol and answers every request with an empty
acceptance, except where its mode makes it misbehave. It imports nothing
from Probe. Parameters:

- `record=PATH`: append every byte read from standard input to PATH.
- `pidfile=PATH`: start a sleeping grandchild that inherits the standard
  streams, and write its process ID to PATH.
- `handshake=PATH`: write the JSON document in PATH as the handshake.
- `responses=PATH`: the JSON document in PATH is a list of objects with a
  `subject`, the four subject and request members of a request, and the
  `response` to it without `type` and `id`. A request whose members equal
  a subject gets that response; any other request gets the default
  acceptance, or a bad-request response in scripted mode. Tests inject
  observations this way without any format logic in the stub.
- `size=N`: the number of bytes for the flood and overlong modes, and of
  MiB for the allocation modes.
- `after=N`: answer the first N requests normally before the mode applies.
- `sessions=PATH`: the JSON document in PATH is a list of argument lists, each
  a mode with its parameters. The first process takes the first list, the
  next one the second, and so on, and the last list applies to all further
  ones. They add to the parameters of the command. PATH with the suffix
  `.started` counts the processes with one byte for each.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time

FIXED = "urn:opentlv:corpus:standard:fixed:1"
HANDSHAKE = {
    "type": "handshake",
    "version": 1,
    "adapter": {"name": "stub-adapter", "version": "0"},
    "implementation": {"name": "stub-implementation", "version": "0"},
    "standards": [
        {
            "ref": FIXED,
            "rules": ["flat"],
            "requests": [{"operation": "decode", "strictness": "strict", "view": "sequence"}],
            "configurations": True,
            "capabilities": [],
        }
    ],
    "limits": {"complete": False, "known": [{"id": "value-length", "description": "Values up to 255 octets"}]},
}
FOREVER = 3600


def spin() -> None:
    """Use CPU time until a limit ends the process. The bound protects a run without a limit."""
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        pass


def main() -> None:
    mode = sys.argv[1]
    parameters = dict(argument.split("=", 1) for argument in sys.argv[2:])
    if "sessions" in parameters:
        with open(parameters["sessions"] + ".started", "ab") as started:
            started.write(b".")
            started.flush()
            number = started.tell()
        with open(parameters["sessions"], encoding="utf-8") as file:
            scripts = json.load(file)
        mode, *changed = scripts[min(number, len(scripts)) - 1]
        parameters.update(argument.split("=", 1) for argument in changed)
    size = int(parameters.get("size", "0"))
    after = int(parameters.get("after", "0"))
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    record = open(parameters["record"], "ab") if "record" in parameters else None

    def read() -> bytes:
        line = stdin.readline()
        if record is not None:
            record.write(line)
            record.flush()
        return line

    def write(value: object, end: bytes = b"\n") -> None:
        stdout.write(json.dumps(value).encode("utf-8") + end)
        stdout.flush()

    if "pidfile" in parameters:
        # The grandchild holds the adapter's standard output and error open.
        grandchild = subprocess.Popen(
            [sys.executable, "-c", f"import time; time.sleep({FOREVER})"],
            stdin=subprocess.DEVNULL,
            stdout=sys.stdout.fileno(),
            stderr=sys.stderr.fileno(),
        )
        with open(parameters["pidfile"], "w", encoding="ascii") as file:
            file.write(str(grandchild.pid))

    hello = json.loads(read())
    if mode == "no-version" or 1 not in hello["versions"]:
        sys.stderr.write("stub-adapter: no common protocol version\n")
        sys.exit(3)
    if mode == "slow-handshake":
        time.sleep(FOREVER)
    if mode == "spin-handshake":
        spin()
    if mode == "banner":
        stdout.write(b"stub-adapter 0 starting\n")
    if mode == "close-stdin":
        # Stop reading before the handshake, so that every request fails to write.
        os.close(0)
    if "handshake" in parameters:
        with open(parameters["handshake"], encoding="utf-8") as file:
            write(json.load(file))
    else:
        write(HANDSHAKE, b"\r\n" if mode == "crlf" else b"\n")

    if mode == "close-stdin":
        time.sleep(FOREVER)

    responses: list[dict[str, object]] = []
    if "responses" in parameters:
        with open(parameters["responses"], encoding="utf-8") as file:
            responses = json.load(file)

    count = 0
    while True:
        line = read()
        if not line:
            break
        request = json.loads(line)
        count += 1
        response: dict[str, object] = {"type": "response", "id": request["id"], "status": "completed"}
        response["observation"] = {"outcome": "accept", "elements": []}
        subject = {name: request[name] for name in ("standard", "configuration", "input", "request")}
        for entry in responses:
            if entry["subject"] == subject:
                response = {"type": "response", "id": request["id"], **entry["response"]}  # type: ignore[dict-item]
                break
        else:
            if mode == "scripted":
                response = {"type": "response", "id": request["id"], "status": "bad-request", "detail": "unknown subject"}
        if count <= after:
            write(response)
            continue
        if mode == "contaminate":
            stdout.write(b"decoding 1 element\n")
        elif mode == "invalid-response":
            del response["observation"]
        elif mode == "verdict":
            response["verdict"] = "pass"
        elif mode == "wrong-id":
            response["id"] = "x" + request["id"]
        elif mode == "undeclared-limit-id":
            response = {"type": "response", "id": request["id"], "status": "unsupported", "cause": "limit"}
            response["limit"] = "tag-width"
        elif mode == "unsupported":
            response = {"type": "response", "id": request["id"], "status": "unsupported"}
            response.update(
                [
                    {"cause": "limit", "limit": "value-length", "native_code": "E2BIG"},
                    {"cause": "limit", "detail": "too deep"},
                    {"cause": "configuration"},
                ][(count - 1) % 3]
            )
        elif mode == "bad-request":
            response = {"type": "response", "id": request["id"], "status": "bad-request", "detail": "no"}
        elif mode == "crash":
            sys.stderr.write("Traceback (most recent call last):\nstub-adapter: internal error\n")
            sys.stderr.flush()
            os._exit(70)
        elif mode == "crash-partial":
            stdout.write(b'{"type": "resp')
            stdout.flush()
            os._exit(71)
        elif mode == "close-stdout":
            stdout.close()
            os.close(1)
            time.sleep(FOREVER)
        elif mode == "hang":
            time.sleep(FOREVER)
        elif mode == "spin":
            spin()
        elif mode == "spin-ignoring-signal":
            signal.signal(signal.SIGXCPU, signal.SIG_IGN)
            spin()
        elif mode == "spin-child":
            # The adapter itself only waits, and answers when the child has ended.
            subprocess.run([sys.executable, "-I", "-c", "while True: pass"], stdin=subprocess.DEVNULL)
        elif mode == "raise-signal":
            os.kill(os.getpid(), int(parameters["signal"]))
            time.sleep(FOREVER)
        elif mode == "allocate":
            bytearray(size * 1024 * 1024)
        elif mode == "allocate-and-answer":
            try:
                bytearray(size * 1024 * 1024)
            except MemoryError:
                response = {"type": "response", "id": request["id"], "status": "bad-request", "detail": "no memory"}
        elif mode == "overlong":
            stdout.write(b'{"type": "response",' + b" " * size + b"}\n")
            stdout.flush()
            continue
        elif mode == "overlong-unterminated":
            stdout.write(b" " * size)
            stdout.flush()
            time.sleep(FOREVER)
        elif mode == "stderr-flood":
            sys.stderr.buffer.write(b"e" * (size - 1) + b"\n")
            sys.stderr.buffer.flush()
        elif mode == "both-streams":
            # Keep both pipes busy with a valid padded record and diagnostics.
            def diagnostics() -> None:
                sys.stderr.buffer.write(b"e" * size)
                sys.stderr.buffer.flush()

            writer = threading.Thread(target=diagnostics)
            writer.start()
            write(response, b" " * size + b"\n")
            writer.join()
            continue
        write(response, b"\r\n" if mode == "crlf" else b"\n")

    if mode == "ignore-eof":
        time.sleep(FOREVER)
    if mode == "spin-exit":
        spin()
    if mode == "trailing-output":
        write({"type": "response", "id": "late", "status": "bad-request"})
    if mode == "exit-nonzero":
        sys.exit(5)


if __name__ == "__main__":
    main()
