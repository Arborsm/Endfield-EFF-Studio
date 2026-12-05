"""Small semantic-version comparison helpers shared by dependency probes."""
from __future__ import annotations

import re


def parse_version_tuple(raw: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r'\d+', str(raw or ''))]
    return tuple(nums) if nums else (0,)


def is_newer_version(local_ver: str, remote_ver: str) -> bool:
    """True when ``remote_ver`` is numerically newer than ``local_ver``."""
    if not remote_ver or not local_ver:
        return False
    lt = parse_version_tuple(local_ver)
    rt = parse_version_tuple(remote_ver)
    n = max(len(lt), len(rt))
    lt_pad = lt + (0,) * (n - len(lt))
    rt_pad = rt + (0,) * (n - len(rt))
    return rt_pad > lt_pad
