"""Seams for features that are not in v1, so they can be added without touching the builder.

Plinth v1 is manual: someone traces or types the plan in the editor, and the builder furnishes rooms
by rules. Two kinds of plug-in are expected later, and both only ever produce ordinary plan JSON,
which then goes through validation, the editor and the builder like any hand-made plan:

* a **plan reader** turns a drawing (image or PDF) into a draft plan for a person to review;
* a **furnisher** turns a prompt ("Scandinavian, light oak, family of four") into a style and
  per-room furniture lists.

Implementations register under a name with :func:`register_reader` / :func:`register_furnisher`
(or the ``plinth.readers`` / ``plinth.furnishers`` entry-point groups) and are looked up by name.
Nothing in v1 calls a model or a remote service.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Any, Protocol, runtime_checkable

from .models import Plan


@dataclass(frozen=True)
class Drawing:
    """A plan drawing handed to a reader."""

    data: bytes
    media_type: str  # "image/png", "image/jpeg", "application/pdf"
    units_hint: str | None = None  # "ft" or "m" when the person knows it
    scale_hint: float | None = None  # plan units per pixel, when known (e.g. from calibration)


@dataclass
class Note:
    """Something a reader or furnisher wants a person to check."""

    message: str
    element_id: str | None = None
    confidence: float | None = None  # 0..1


@dataclass
class PlanDraft:
    plan: Plan
    notes: list[Note] = field(default_factory=list)


@runtime_checkable
class PlanReader(Protocol):
    name: str

    def read(self, drawing: Drawing) -> PlanDraft:
        """Return a draft plan. Never treat the result as final: it goes to the editor for review."""
        ...


@dataclass(frozen=True)
class FurnishRequest:
    plan: Plan
    prompt: str
    level_ids: tuple[str, ...] = ()  # empty means every level
    room_ids: tuple[str, ...] = ()  # empty means every room


@dataclass
class FurnishResult:
    """A new plan with ``style`` and room ``furniture`` lists filled in, plus notes."""

    plan: Plan
    notes: list[Note] = field(default_factory=list)


@runtime_checkable
class Furnisher(Protocol):
    name: str

    def furnish(self, request: FurnishRequest) -> FurnishResult: ...


_READERS: dict[str, PlanReader] = {}
_FURNISHERS: dict[str, Furnisher] = {}


def register_reader(reader: PlanReader) -> PlanReader:
    _READERS[reader.name] = reader
    return reader


def register_furnisher(furnisher: Furnisher) -> Furnisher:
    _FURNISHERS[furnisher.name] = furnisher
    return furnisher


def _load(group: str, into: dict[str, Any]) -> None:
    for ep in entry_points(group=group):
        if ep.name not in into:
            into[ep.name] = ep.load()()


def get_reader(name: str) -> PlanReader:
    if name not in _READERS:
        _load("plinth.readers", _READERS)
    try:
        return _READERS[name]
    except KeyError:
        raise LookupError(f"no plan reader named {name!r}; installed: {sorted(_READERS)}") from None


def get_furnisher(name: str) -> Furnisher:
    if name not in _FURNISHERS:
        _load("plinth.furnishers", _FURNISHERS)
    try:
        return _FURNISHERS[name]
    except KeyError:
        raise LookupError(f"no furnisher named {name!r}; installed: {sorted(_FURNISHERS)}") from None
