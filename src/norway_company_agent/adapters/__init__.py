from __future__ import annotations

from typing import Any
from .base import BaseSourceAdapter
from .sources import (
    FinancialsAdapter,
    GovernanceRolesAdapter,
    GroupStructureAdapter,
    HiringAdapter,
    RegistrySocialAdapter,
    SiteActivityAdapter,
    SiteNewsAdapter,
    SocialProfilesAdapter,
    SubunitsAdapter,
)

DEFAULT_ADAPTERS: list[BaseSourceAdapter] = [
    RegistrySocialAdapter(),
    SocialProfilesAdapter(),
    SiteActivityAdapter(),
    HiringAdapter(),
    SiteNewsAdapter(),
    SubunitsAdapter(),
    GovernanceRolesAdapter(),
    FinancialsAdapter(),
    GroupStructureAdapter(),
]


def extract_all_adapter_observations(
    profile: dict[str, Any],
    adapters: list[BaseSourceAdapter] | None = None,
) -> list[dict[str, Any]]:
    """Execute configured adapters and collect unique, validated ExternalObservation objects."""
    active_adapters = adapters or DEFAULT_ADAPTERS
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for adapter in active_adapters:
        # One source breaking must not discard every other source's facts for the company.
        try:
            observations = adapter.extract_observations(profile)
        except Exception as exc:  # noqa: BLE001
            profile.setdefault("adapter_errors", []).append(
                {"adapter": type(adapter).__name__, "error": f"{type(exc).__name__}: {exc}"[:300]}
            )
            continue
        for obs in observations:
            obs_id = str(obs.get("id") or "")
            if obs_id and obs_id not in seen_ids:
                seen_ids.add(obs_id)
                results.append(obs)

    return results
