"""The charging mode."""

from homeassistant.components.select import SelectEntity
from homeassistant.util import dt as dt_util

from .charger import MODE_CUSTOM, MODE_ECO
from .entity import ChargerEntity

MODES = {"eco": MODE_ECO, "customized": MODE_CUSTOM}
NAMES = {code: name for name, code in MODES.items()}


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([ModeSelect(entry.runtime_data, "mode")])


class ModeSelect(ChargerEntity, SelectEntity):
    """ECO or customized; unknown while the app has set another mode."""

    _attr_options = list(MODES)

    @property
    def current_option(self) -> str | None:
        return NAMES.get(self.coordinator.data.mode)

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_command(
            self.coordinator.charger.set_mode(MODES[option], dt_util.now())
        )
