# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""A Probe-owned stub adapter that shows which adapter processes ran at the same time.

Usage: `python plan_adapter.py DIRECTORY`. It imports nothing from Probe. All
processes of one plan share the directory, which has `script.json`:

- `handshakes`: the handshakes by the number of the process, from 0. The last
  one applies to all further processes.
- `actions`: an object by the input octets of a request. `after` waits until all
  files with the listed names exist. `do` is then `crash`, `hang`, or `spin`
  instead of an answer. `response` has the members of the answer, which is an empty
  acceptance without it. `stderr` is written to standard error first.

Each process writes its own files, so that no two processes share one:

- `process-N`: its process ID. N counts the processes.
- `live-N`: exists until the process ends by itself.
- `seen-N`: one line with the number of live processes for each moment that it looked.
- `requests-N`: the octets of each request, in order.
- `received-OCTETS`, `answered-OCTETS`: that request was read, or answered.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def main() -> None:
    directory = Path(sys.argv[1])
    script = json.loads((directory / "script.json").read_text(encoding="utf-8"))
    number = 0
    while True:
        try:
            # Only one process can create a file.
            with open(directory / f"process-{number}", "x", encoding="ascii") as file:
                file.write(f"{os.getpid()}\n")
            break
        except FileExistsError:
            number += 1
    (directory / f"live-{number}").touch()

    def live() -> int:
        found = len(list(directory.glob("live-*")))
        with open(directory / f"seen-{number}", "a", encoding="ascii") as seen:
            seen.write(f"{found}\n")
        return found

    def write(value: object) -> None:
        sys.stdout.write(json.dumps(value) + "\n")
        sys.stdout.flush()

    live()
    sys.stdin.readline()
    handshakes = script["handshakes"]
    write(handshakes[min(number, len(handshakes) - 1)])
    for line in sys.stdin:
        request = json.loads(line)
        octets = request["input"]["octets"]
        with open(directory / f"requests-{number}", "a", encoding="ascii") as requests:
            requests.write(f"{octets}\n")
        (directory / f"received-{octets}").touch()
        action = script["actions"].get(octets, {})
        while not all((directory / name).exists() for name in action.get("after", ())):
            time.sleep(0.01)
        live()
        sys.stderr.write(action.get("stderr", ""))
        do = action.get("do")
        if do == "crash":
            (directory / f"live-{number}").unlink()
            os._exit(70)
        if do == "hang":
            time.sleep(3600)
        if do == "spin":
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                pass
        accepted = {"status": "completed", "observation": {"outcome": "accept", "elements": []}}
        write({"type": "response", "id": request["id"], **action.get("response", accepted)})
        (directory / f"answered-{octets}").touch()
    live()
    (directory / f"live-{number}").unlink()


if __name__ == "__main__":
    main()
