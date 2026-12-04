"""Models for backend routes, frontend API calls and the matches between them."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from neuroverse.models.common import Confidence, NeuroModel


class MatchStatus(StrEnum):
    CONFIRMED = "confirmed"  # path and method both match with no unresolved parts
    HEURISTIC = "heuristic"  # plausible match with caveats (see ApiMatch.reason)
    METHOD_MISMATCH = "method_mismatch"  # path matches but the HTTP method does not


class RouteDef(NeuroModel):
    """A backend route discovered by static analysis."""

    id: str
    framework: str = Field(description="flask, fastapi or django.")
    method: str = Field(description="Upper-case HTTP method, or ANY.")
    path: str = Field(description="Full path including known prefixes, as composed.")
    normalized_path: str = Field(description="Parameters replaced with {}; no trailing slash.")
    handler: str | None = None
    file: str
    line: int = Field(ge=1)
    confidence: Confidence
    note: str | None = Field(default=None, description="Caveat that lowered confidence, if any.")


class ApiCall(NeuroModel):
    """A frontend HTTP call discovered by lexical analysis."""

    id: str
    library: str = Field(description="fetch or axios.")
    method: str | None = Field(default=None, description="None when it cannot be determined.")
    raw: str = Field(description="URL expression as written (truncated).")
    path: str | None = Field(default=None, description="Normalized path; None when dynamic.")
    base_unknown: bool = Field(
        default=False, description="URL starts with an unresolved base (e.g. an env variable)."
    )
    external: bool = Field(default=False, description="Absolute URL to a non-local host.")
    dynamic: bool = Field(default=False, description="The endpoint could not be resolved.")
    file: str
    line: int = Field(ge=1)
    confidence: Confidence


class ApiBaseUrl(NeuroModel):
    value: str | None = Field(default=None, description="Literal value; None for env variables.")
    source: str = Field(description="Variable or expression the value came from.")
    kind: str = Field(description="literal or env.")
    file: str
    line: int = Field(ge=1)


class ApiMatch(NeuroModel):
    call_id: str
    route_id: str
    status: MatchStatus
    reason: str
    confidence: Confidence


class ApiIntelligence(NeuroModel):
    routes: list[RouteDef] = Field(default_factory=list)
    calls: list[ApiCall] = Field(default_factory=list)
    matches: list[ApiMatch] = Field(default_factory=list)
    base_urls: list[ApiBaseUrl] = Field(default_factory=list)
