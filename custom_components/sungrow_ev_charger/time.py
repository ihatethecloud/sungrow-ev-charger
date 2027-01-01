"""Start and end of customized mode's daily window."""

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.util import dt as dt_util

from .entity import ChargerEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [WindowTime(coordinator, "start_time"), WindowTime(coordinator, "end_time")]
    )


class WindowTime(ChargerEntity, TimeEntity):
    """One end of the window."""

    @property
    def native_value(self) -> time | None:
        window = self.coordinator.charger.pending_window or self.coordinator.data.window
        if window is None:
            return None
        return window[0 if self.translation_key == "start_time" else 1]

    async def async_set_value(self, value: time) -> None:
        value = value.replace(second=0, microsecond=0)
        end = "start" if self.translation_key == "start_time" else "end"
        await self.coordinator.async_command(
            self.coordinator.charger.set_window(dt_util.now(), **{end: value})
        )
