"""Leaves days out of FPP's schedule or changes their times, and puts them back.

FPP has no command to skip something while nothing plays. But each entry of its
schedule has a first day, and FPP follows a changed one at once. So an entry
that has to skip today gets tomorrow as its first day. That way, the schedule
goes on as usual afterwards even if nobody can put the old day back.

For another time, there is also an entry for just that day. It takes the place
of the usual one, which goes to the end, because the order of the entries tells
FPP which show is more important.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

START, ENABLED = "startDate", "enabled"
# What tells entries apart when someone changed the rest of them
SAME = ("playlist", "command", "args", "day", "startTime")

# How FPP says that something is for all days of the week
EVERY_DAY = 7
DAY = 24 * 60 * 60

Entry = dict[str, Any]


@dataclass(slots=True)
class Patch:
    """A change of an entry, to undo it."""

    entry: Entry  # as it was
    after: dict[str, Any]
    # Entries for one day each, the first of them in the place of the usual one
    once: list[Entry] = field(default_factory=list)

    def undo(self, entry: Entry) -> Entry:
        """Put back what was changed, and leave the rest."""
        found = {key: value for key, value in entry.items() if key not in self.after}
        found |= {key: self.entry[key] for key in self.after if key in self.entry}
        # In the same order, so that a schedule that was put back is the same
        return {key: found[key] for key in entry if key in found}

    def is_on(self, entry: Entry) -> bool:
        """Return whether an entry still has this change."""
        return all(entry.get(key) == value for key, value in self.after.items())


def make_changes(entries: Iterable[Entry], patches: Iterable[Patch]) -> list[Entry]:
    """Return a schedule with changes."""
    found, moved = list(entries), []
    for patch in patches:
        index = found.index(patch.entry)
        changed = patch.entry | patch.after
        if patch.once:
            found[index] = patch.once[0]
            moved += [*patch.once[1:], changed]
        else:
            found[index] = changed
    return found + moved


def put_back(entries: Iterable[Entry], patches: Iterable[Patch]) -> list[Entry]:
    """Return a schedule without the changes, but with what people changed."""
    found: list[Entry | None] = list(entries)
    left = []
    # First those with an entry for one day, which tells where the usual one was
    for patch in sorted(patches, key=lambda patch: not _has(found, patch.once)):
        changed = patch.entry | patch.after
        spots = [found.index(entry) for entry in patch.once if entry in found]
        if changed not in found or (patch.once and not spots):
            left.append(patch)
            continue
        # The usual one is behind those for one day.
        index = len(found) - 1 - found[::-1].index(changed)
        _restore(found, index, spots, patch.entry)
    # Someone edited these in the meantime.
    for patch in left:
        spots = [found.index(entry) for entry in patch.once if entry in found]
        for index, entry in enumerate(found):
            if (
                entry is not None
                and index not in spots
                and patch.is_on(entry)
                and all(entry.get(key) == patch.entry.get(key) for key in SAME)
            ):
                _restore(found, index, spots, patch.undo(entry))
                break
        else:
            for spot in spots:
                found[spot] = None
    return [entry for entry in found if entry is not None]


def _has(found: list[Entry | None], once: list[Entry]) -> bool:
    return any(entry in found for entry in once)


def _restore(
    found: list[Entry | None], index: int, spots: list[int], usual: Entry
) -> None:
    """Put an entry back to where it was."""
    for old in (index, *spots):
        found[old] = None
    found[spots[0] if spots else index] = usual


def on_day(entry: Entry, start: datetime, end: datetime | None = None) -> Entry:
    """Return an entry that does the same on one day, at another time."""
    day, end = start.date().isoformat(), end or start
    return entry | {
        ENABLED: 1,
        "day": EVERY_DAY,
        START: day,
        "endDate": day,
        "startTime": f"{start:%H:%M:%S}",
        "startTimeOffset": 0,
        # On the next day if it is before the start
        "endTime": f"{end:%H:%M:%S}",
        "endTimeOffset": 0,
    }


def shift(entry: Entry, start: int, end: int) -> Entry:
    """Return an entry with other times on all days, by a number of seconds."""
    found = dict(entry)
    for key, seconds in (("startTime", start), ("endTime", end)):
        text = str(entry.get(key) or "")
        if not seconds or not text:
            continue
        if ":" in text:
            hours, minutes, rest = (int(part) for part in (text + ":0").split(":")[:3])
            time = (hours * 3600 + minutes * 60 + rest + seconds) % DAY
            found[key] = f"{time // 3600:02}:{time // 60 % 60:02}:{time % 60:02}"
        else:
            # At sunset, for example, and so many minutes later
            offset = f"{key}Offset"
            found[offset] = int(entry.get(offset) or 0) + round(seconds / 60)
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
