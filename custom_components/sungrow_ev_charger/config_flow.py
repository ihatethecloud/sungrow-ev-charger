"""Config flow."""

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT

from .charger import PORTS, Charger
from .const import CONF_CHARGER_UNIT, CONF_INVERTER_UNIT, DOMAIN
from .modbus import ModbusClient, ModbusError

UNIT = vol.All(vol.Coerce(int), vol.Range(min=1, max=248))
SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=502): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
        vol.Required(CONF_INVERTER_UNIT, default=1): UNIT,
        vol.Required(CONF_CHARGER_UNIT, default=4): UNIT,
    }
)


class SungrowEvChargerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the dongle's address and check that the charger answers."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_entries_match(
                {
                    CONF_HOST: user_input[CONF_HOST],
                    CONF_CHARGER_UNIT: user_input[CONF_CHARGER_UNIT],
                }
            )
            client = ModbusClient(user_input[CONF_HOST], user_input[CONF_PORT])
            try:
                state = await Charger(
                    client,
                    user_input[CONF_INVERTER_UNIT],
                    user_input[CONF_CHARGER_UNIT],
                ).read()
            except ModbusError:
                errors["base"] = "cannot_connect"
            else:
                if state.port in PORTS:
                    return self.async_create_entry(
                        title="Sungrow EV Charger", data=user_input
                    )
                errors["base"] = "not_linked"
            finally:
                await client.close()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input),
            errors=errors,
        )
