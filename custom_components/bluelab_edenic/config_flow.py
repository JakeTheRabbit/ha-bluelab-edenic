"""Config flow for Bluelab Edenic integration."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    EdenicApiClient,
    EdenicApiError,
    EdenicAuthError,
    EdenicConnectionError,
)
from .const import (
    CONF_API_KEY,
    CONF_INCLUDE_EMPTY_DEVICES,
    CONF_ORG_ID,
    CONF_SCAN_INTERVAL,
    CONF_STALE_MINUTES,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_STALE_MINUTES,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MAX_STALE_MINUTES,
    MIN_SCAN_INTERVAL,
    MIN_STALE_MINUTES,
)

_LOGGER = logging.getLogger(__name__)

API_KEY_SELECTOR = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD)
)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ORG_ID): str,
        vol.Required(CONF_API_KEY): API_KEY_SELECTOR,
    }
)

STEP_REAUTH_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY): API_KEY_SELECTOR,
    }
)


class BluelabEdenicConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Bluelab Edenic."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step where the user enters Org ID and API key."""
        errors: dict[str, str] = {}

        if user_input is not None:
            org_id = user_input[CONF_ORG_ID].strip()
            api_key = user_input[CONF_API_KEY].strip()

            await self.async_set_unique_id(org_id)
            self._abort_if_unique_id_configured()

            session = async_get_clientsession(self.hass)
            client = EdenicApiClient(session, org_id, api_key)

            try:
                devices = await client.async_validate_credentials()
            except EdenicAuthError:
                errors["base"] = "invalid_auth"
            except EdenicConnectionError:
                errors["base"] = "cannot_connect"
            except EdenicApiError as err:
                _LOGGER.error("Edenic API error during setup: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error during Bluelab Edenic setup")
                errors["base"] = "unknown"
            else:
                title = f"Bluelab Edenic ({org_id[:8]})"
                _LOGGER.info(
                    "Validated Bluelab Edenic org %s with %d device(s)",
                    org_id,
                    len(devices),
                )
                return self.async_create_entry(
                    title=title,
                    data={
                        CONF_ORG_ID: org_id,
                        CONF_API_KEY: api_key,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle re-authentication when the Edenic API key expires."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Prompt user for a new Edenic API key."""
        errors: dict[str, str] = {}
        reauth_entry = self._get_reauth_entry()

        if user_input is not None:
            org_id = reauth_entry.data[CONF_ORG_ID]
            api_key = user_input[CONF_API_KEY].strip()

            session = async_get_clientsession(self.hass)
            client = EdenicApiClient(session, org_id, api_key)

            try:
                await client.async_validate_credentials()
            except EdenicAuthError:
                errors["base"] = "invalid_auth"
            except (EdenicConnectionError, EdenicApiError):
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error during Bluelab Edenic reauth")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    data_updates={CONF_API_KEY: api_key},
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return BluelabEdenicOptionsFlowHandler()


class BluelabEdenicOptionsFlowHandler(OptionsFlow):
    """Handle options for Bluelab Edenic."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the integration options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current_interval = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        include_empty = self.config_entry.options.get(
            CONF_INCLUDE_EMPTY_DEVICES, False
        )
        stale_minutes = self.config_entry.options.get(
            CONF_STALE_MINUTES, DEFAULT_STALE_MINUTES
        )

        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=current_interval): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
                vol.Required(CONF_STALE_MINUTES, default=stale_minutes): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_STALE_MINUTES, max=MAX_STALE_MINUTES),
                ),
                vol.Required(
                    CONF_INCLUDE_EMPTY_DEVICES, default=include_empty
                ): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
