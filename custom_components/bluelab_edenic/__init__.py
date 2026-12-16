"""The Bluelab Edenic integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import EdenicApiClient
from .const import CONF_API_KEY, CONF_ORG_ID, DOMAIN, PLATFORMS
from .coordinator import EdenicDataUpdateCoordinator

type EdenicConfigEntry = ConfigEntry[EdenicDataUpdateCoordinator]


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
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(
    hass: HomeAssistant, entry: EdenicConfigEntry
) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EdenicConfigEntry) -> bool:
    """Unload a Bluelab Edenic config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unload_ok
