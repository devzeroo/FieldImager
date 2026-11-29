"""SOURCE protection check (SDD 12.3): one fresh look at sysfs, the ioctls and the mounts."""

from __future__ import annotations

from collections.abc import Callable

from fieldimager.core.model import ProtectionState
from fieldimager.core.paths import HostPaths
from fieldimager.devices.sysfs import Disk, Identity, holders, identity, read_disk
from fieldimager.protection import blockdev
from fieldimager.protection.mounts import mounted_devnums


def check_source(
    paths: HostPaths,
    expected: Disk,
    expected_identity: Identity,
    on_source_port: Callable[[Disk], bool],
    get_ro: Callable[[str], bool] = blockdev.get_ro,
) -> ProtectionState:
    """Every item of 12.3 for the disk and each partition.

    ``expected`` is the disk as it was validated; a disk that vanished, changed
    device number or moved away from the SOURCE port is reported as such.
    """
    current = read_disk(paths, expected.name)
    if current is None or current.devnum != expected.devnum:
        return ProtectionState(False, (), False, 0, identity_ok=False, on_source_port=False)
    ro = current.ro and _ioctl_ro(get_ro, str(paths.at(current.node)))
    parts_ro = tuple(
        part.ro and _ioctl_ro(get_ro, str(paths.at(f"/dev/{part.name}")))
        for part in current.partitions
    )
    mounted = bool(current.devnums() & mounted_devnums(paths.proc))
    same_parts = [p.name for p in current.partitions] == [p.name for p in expected.partitions]
    return ProtectionState(
        ro=ro,
        parts_ro=parts_ro,
        mounted=mounted,
        holders=len(holders(paths, current)),
        identity_ok=same_parts and identity(paths, current) == expected_identity,
        on_source_port=on_source_port(current),
    )


def _ioctl_ro(get_ro: Callable[[str], bool], node: str) -> bool:
    try:
        return get_ro(node)
    except OSError:
        return False  # cannot prove it is read-only: fail closed
