"""Feature profiles: which daily features describe a given kind of organisation (Phase 3.5).

A profile is the list of daily features for one platform, plus the few rules the scoring needs to read them:
which family ("group") each feature belongs to, what kind it is (count, hour, size, ratio) and which hour features
are suspicious in both directions.

  cert        the CERT r4.2 company data: logon, USB, files, e-mail, web  (Phases 1 to 3, unchanged)
  workspace   Google Workspace: sign-ins, IPs and countries, Drive, third-party apps  (Phase 3.5)

The scoring code (engine.drift, engine.baseline) takes a profile and defaults to `cert`, so everything built before
Phase 3.5 behaves exactly as it did. A "college" profile (attendance, gate scans) is added in Phase 8 in the same way.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Tuple, Union

from engine.features.catalog import FEATURES as CERT_FEATURES
from engine.features.catalog import ID_COLUMNS
from engine.features.workspace_catalog import WORKSPACE_FEATURES

Feature = Tuple[str, str, str, str]  # (name, group, kind, description)


@dataclass(frozen=True)
class FeatureProfile:
    name: str
    description: str
    features: Tuple[Feature, ...]
    two_sided: FrozenSet[str] = frozenset({"first_logon_hour"})  # unusual in either direction; the rest only when higher
    names: List[str] = field(init=False, repr=False, compare=False)
    behaviour: List[str] = field(init=False, repr=False, compare=False)
    group_of: Dict[str, str] = field(init=False, repr=False, compare=False)
    kind_of: Dict[str, str] = field(init=False, repr=False, compare=False)
    hour_features: List[str] = field(init=False, repr=False, compare=False)
    columns: List[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        names = [f[0] for f in self.features]
        if len(set(names)) != len(names):
            raise ValueError(f"profile {self.name}: duplicate feature names")
        for n in self.two_sided:
            if n not in names:
                raise ValueError(f"profile {self.name}: two-sided feature {n} is not in the profile")
        s = object.__setattr__
        s(self, "names", names)
        s(self, "behaviour", [f[0] for f in self.features if f[2] != "context"])
        s(self, "group_of", {f[0]: f[1] for f in self.features})
        s(self, "kind_of", {f[0]: f[2] for f in self.features})
        s(self, "hour_features", [f[0] for f in self.features if f[2] == "hour"])
        s(self, "columns", list(ID_COLUMNS) + names)


CERT = FeatureProfile("cert", "CERT r4.2 company data: logon, USB, files, e-mail, web", tuple(CERT_FEATURES))
WORKSPACE = FeatureProfile("workspace", "Google Workspace: sign-ins, IPs and countries, Drive, third-party apps",
                           tuple(WORKSPACE_FEATURES))

PROFILES: Dict[str, FeatureProfile] = {p.name: p for p in (CERT, WORKSPACE)}


def get_profile(profile: Union[str, FeatureProfile, None] = None) -> FeatureProfile:
    """Profile by name (or pass one through). None means `cert`, the default everywhere."""
    if profile is None:
        return CERT
    if isinstance(profile, FeatureProfile):
        return profile
    try:
        return PROFILES[profile]
    except KeyError:
        raise ValueError(f"unknown feature profile {profile!r}; choose from {sorted(PROFILES)}") from None
