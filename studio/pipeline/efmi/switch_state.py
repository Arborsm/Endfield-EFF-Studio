"""Compatibility re-exports for EFMI switch-state helpers.

All canonical switch-state domain, condition intersection, and default
visibility functions reside in ``studio.pipeline.efmi.switch_states``. This
module re-exports them so existing imports continue to work seamlessly.
"""
from __future__ import annotations

from studio.pipeline.efmi.switch_states import (
    condition_variables,
    intersect_switch_conditions,
    pass_through_visible,
    switch_states,
    visible_at_defaults,
)

__all__ = [
    'condition_variables',
    'intersect_switch_conditions',
    'pass_through_visible',
    'switch_states',
    'visible_at_defaults',
]
