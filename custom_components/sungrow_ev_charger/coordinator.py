"""Polling and command handling."""

from __future__ import annotations

import logging
from collections.abc import Awaitable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .charger import Charger, ChargerError, State
from .const import DOMAIN, SCAN_INTERVAL
from .modbus import ModbusError

_LOGGER = logging.getLogger(__name__)

type ChargerConfigEntry = ConfigEntry[ChargerCoordinator]


class ChargerCoordinator(DataUpdateCoordinator[State]):
    """Polls the charger and runs commands."""

    config_entry: ChargerConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: ChargerConfigEntry, charger: Charger
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.charger = charger

    async def _async_update_data(self) -> State:
        try:
            return await self.charger.read()
        except ModbusError as err:
            raise UpdateFailed(str(err)) from err

    async def async_command(self, command: Awaitable[None]) -> None:
        """Run a command, report a failure to the user, and refresh either way."""
        try:
            await command
        except ChargerError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key=err.key,
                translation_placeholders=err.placeholders,
            ) from err
        except ModbusError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="communication",
                translation_placeholders={"error": str(err)},
            ) from err
        finally:
            await self.async_refresh()
