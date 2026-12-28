"""Calendar with the shows that FPP's schedule plays."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import FppShow
from .coordinator import FppConfigEntry, FppSystemCoordinator
from .entity import FppEntity, async_remove_entities, is_remote
from .moves import is_skipped, moved_start

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the calendar. A remote has no schedule."""
    if is_remote(entry):
        async_remove_entities(hass, entry, Platform.CALENDAR, ["shows"])
    else:
        async_add_entities([FppShowCalendar(entry)])


def _event(show: FppShow) -> CalendarEvent:
    return CalendarEvent(
        summary=show.name.removesuffix(".fseq"),
        start=dt_util.as_local(show.start),
        # Something that starts and ends at once still needs a length.
        end=dt_util.as_local(max(show.end, show.start + timedelta(minutes=1))),
    )


class FppShowCalendar(FppEntity[FppSystemCoordinator], CalendarEntity):
    """The shows of the next weeks, as far as FPP plans ahead."""

    _attr_translation_key = "shows"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, "shows")
        self._entry_id = entry.entry_id

    @property
    def _shows(self) -> list[FppShow]:
        return [
            replace(show, start=moved_start(self.hass, self._entry_id, show.start))
            for show in self.coordinator.data.shows
            if not is_skipped(self.hass, self._entry_id, show.start)
        ]

    @property
    def event(self) -> CalendarEvent | None:
        """Return the show that runs, or the next one."""
        now = dt_util.utcnow()
        coming = [show for show in self._shows if show.end > now]
        if not coming:
            return None
        return _event(min(coming, key=lambda show: show.start))

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Return the shows in a period."""
        return [
            _event(show)
            for show in self._shows
            if show.start < end_date and show.end > start_date
        ]
