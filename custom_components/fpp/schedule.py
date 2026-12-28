"""Leaves days out of FPP's schedule, and puts them back.

FPP has no command to skip something while nothing plays. But each entry of its
schedule has a first day, and FPP follows a changed one at once. So an entry
that has to skip today gets tomorrow as its first day. That way, the schedule
goes on as usual afterwards even if nobody can put the old day back.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

START, ENABLED = "startDate", "enabled"
# What tells entries apart when someone changed the rest of them
SAME = ("playlist", "command", "args", "day", "startTime")

Entry = dict[str, Any]


@dataclass(slots=True)
class Patch:
    """A change of an entry, to undo it."""

    entry: Entry  # as it was
    after: dict[str, Any]

    def undo(self, entry: Entry) -> Entry:
        """Put back what was changed, and leave the rest."""
        found = {key: value for key, value in entry.items() if key not in self.after}
        found |= {key: self.entry[key] for key in self.after if key in self.entry}
        # In the same order, so that a schedule that was put back is the same
        return {key: found[key] for key in entry if key in found}

    def is_on(self, entry: Entry) -> bool:
        """Return whether an entry still has this change."""
        return all(entry.get(key) == value for key, value in self.after.items())


def put_back(entries: Iterable[Entry], patches: Iterable[Patch]) -> list[Entry]:
    """Return a schedule without the changes, but with what people changed."""
    found = list(entries)
    left = [patch for patch in patches if patch.entry | patch.after not in found]
    for patch in patches:
        if (changed := patch.entry | patch.after) in found:
            found[found.index(changed)] = patch.entry
    # Someone edited these in the meantime.
    for patch in left:
        for index, entry in enumerate(found):
            if patch.is_on(entry) and all(
                entry.get(key) == patch.entry.get(key) for key in SAME
            ):
                found[index] = patch.undo(entry)
                break
    return found


def find_entry(entries: list[Entry], loaded: Entry) -> int | None:
    """Return which entry of the file is one that FPP loaded.

    It leaves out those that are not valid, so the numbers can differ.
    """

    def is_it(entry: Entry) -> bool:
        return (
            (entry.get("playlist") or "") == (loaded.get("playlist") or "")
            and (
                bool(entry.get("playlist"))
                or (entry.get("command") == loaded.get("command"))
            )
            and (entry.get("args") or [])
            == (loaded.get("args", entry.get("args")) or [])
            and entry.get("day") == loaded.get("day")
            and entry.get("startTime") == loaded.get("startTimeStr")
            and entry.get("endTime") == loaded.get("endTimeStr")
            and bool(entry.get(ENABLED))
        )

    index = loaded.get("id")
    if isinstance(index, int) and index < len(entries) and is_it(entries[index]):
        return index
    found = [index for index, entry in enumerate(entries) if is_it(entry)]
    return found[0] if len(found) == 1 else None


def is_in_range(day: int, start: int, end: int) -> bool:
    """Do what DateInRange in common_mini.cpp does. Dates can be without year."""
    if start < 10000 or end < 10000:
        start, end, day = start % 10000, end % 10000, day % 10000
        if end < start:
            if day <= end:
                day += 10000
            end += 10000
    return start <= day <= end


def leave_out(entry: Entry, end: int, days: Iterable[date]) -> dict[str, Any]:
    """Return how to change an entry so that it begins after some days.

    The end is the last day as FPP sees it, because it can be a holiday.
    """
    numbers = [day.year * 10000 + day.month * 100 + day.day for day in days]
    following = max(days) + timedelta(days=1)
    text = str(entry.get(START) or "2019-01-01")
    # A holiday, or a date for every year
    every_year = not text[:1].isdigit() or text.startswith("0000")
    start = following.month * 100 + following.day
    if not every_year:
        start += following.year * 10000
    if any(
        # On the last day of an entry, the day after would be next year.
        number % 10000 == end % 10000 if every_year or end < 10000 else number == end
        for number in numbers
    ) or any(is_in_range(number, start, end) for number in numbers):
        return {ENABLED: 0}
    year = "0000" if every_year else f"{following.year:04}"
    return {START: f"{year}-{following:%m-%d}"}
