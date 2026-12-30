"""Stamp a file with OpenTimestamps. Only a salted hash leaves the computer.

    uv run --no-project --with opentimestamps python tools/stamp.py FILE      writes FILE.ots

Anyone can check the result later with the official client (`ots upgrade FILE.ots`, `ots verify FILE.ots`) or at
opentimestamps.org. A fresh stamp is a promise from public calendar servers; it is anchored in Bitcoin some hours later.
"""

import os
import sys

from opentimestamps.calendar import RemoteCalendar
from opentimestamps.core.op import OpAppend, OpSHA256
from opentimestamps.core.serialize import StreamSerializationContext
from opentimestamps.core.timestamp import DetachedTimestampFile

CALENDARS = (
    "https://a.pool.opentimestamps.org",
    "https://b.pool.opentimestamps.org",
    "https://a.pool.eternitywall.com",
    "https://ots.btc.catallaxy.com",
)


def main(name: str) -> None:
    target = name + ".ots"
    if os.path.exists(target):
        sys.exit(f"{target} already exists")
    with open(name, "rb") as file:
        detached = DetachedTimestampFile.from_fd(OpSHA256(), file)
    salted = detached.timestamp.ops.add(OpAppend(os.urandom(16))).ops.add(OpSHA256())
    done = 0
    for url in CALENDARS:
        try:
            salted.merge(
                RemoteCalendar(url, user_agent="blind-balance-sheets").submit(salted.msg, timeout=20)
            )
            done += 1
        except Exception as error:  # noqa: BLE001 - one dead server must not stop the others
            print(url, "failed:", error)
    if done < 2:
        sys.exit("Fewer than two calendars answered; nothing written")
    with open(target, "xb") as file:
        detached.serialize(StreamSerializationContext(file))
    print(f"{target}: {done} calendars, file hash {detached.file_digest.hex()}")


if __name__ == "__main__":
    main(sys.argv[1])
