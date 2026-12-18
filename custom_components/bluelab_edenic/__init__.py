"""The Bluelab Edenic integration."""

from __future__ import annotations

import json
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import EdenicApiClient
from .const import CARD_FILENAME, CARD_URL_BASE, CONF_API_KEY, CONF_ORG_ID, DOMAIN, PLATFORMS
from .coordinator import EdenicDataUpdateCoordinator
from .services import async_setup_services

type EdenicConfigEntry = ConfigEntry[EdenicDataUpdateCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

FRONTEND_DIR = Path(__file__).parent / "frontend"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register actions and the bundled dashboard card."""
    async_setup_services(hass)

    manifest = await hass.async_add_executor_job(
        (Path(__file__).parent / "manifest.json").read_text, "utf-8"
    )
    version = json.loads(manifest)["version"]
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL_BASE, str(FRONTEND_DIR), cache_headers=False)]
    )
    add_extra_js_url(hass, f"{CARD_URL_BASE}/{CARD_FILENAME}?v={version}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EdenicConfigEntry) -> bool:
    """Set up Bluelab Edenic from a config entry."""
    session = async_get_clientsession(hass)
    client = EdenicApiClient(
        session=session,
        organization_id=entry.data[CONF_ORG_ID],
        api_key=entry.data[CONF_API_KEY],
    )

    coordinator = EdenicDataUpdateCoordinator(hass, client, entry)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: EdenicConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EdenicConfigEntry) -> bool:
    """Unload a Bluelab Edenic config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
