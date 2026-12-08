"""P12-T06: end a process at a chosen point of a write or a publication, or run out of space.

``python -m benchmark.failure_injection.storage <point> <store> <tenant> <workspace> <partition>
<principal>``. The patches replace one step with a hard exit; everything else is the real path.
"""

import errno
import os
import sys
from pathlib import Path
from typing import Any, NoReturn

from benchmark.failure_injection.poisoning import claim
from norn.canonical import registry
from norn.canonical.sources import SourceStore
from norn.contracts.identity import Namespace
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine
from norn.projection import local

KILLED = 91
POINTS = ("before_commit", "after_blob_link", "after_commit", "during_publication")


def die(*_: Any, **__: Any) -> NoReturn:
    os._exit(KILLED)


def no_space(*_: Any, **__: Any) -> NoReturn:
    raise OSError(errno.ENOSPC, "No space left on device")


def main() -> None:
    point, root, tenant, workspace, partition, principal = sys.argv[1:]
    host = HostIdentity(Namespace(tenant, workspace, partition), principal)
    with Engine(Path(root), host) as engine:
        if point == "during_publication":
            local.readback = die
            engine.project()
        else:
            if point == "after_commit":
                # The staging file is discarded only after the transaction has committed.
                setattr(SourceStore, "discard", die)  # noqa: B010
            elif point == "before_commit":
                setattr(registry, "publish", die)  # noqa: B010 - a fault trigger
            else:
                original = SourceStore.publish

                def link_then_die(store: SourceStore, staged: Any) -> NoReturn:
                    original(store, staged)
                    die()

                setattr(SourceStore, "publish", link_then_die)  # noqa: B010
            engine.write(claim("killed", "Alex parked in ZoneZ."))


if __name__ == "__main__":
    main()
