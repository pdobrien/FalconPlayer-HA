"""The dashboard card comes with the integration."""

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.core import HomeAssistant

from .conftest import add
from .fake_fpp import FakeFpp


def card_urls(hass: HomeAssistant) -> list[str]:
    return [url for url in hass.data[DATA_EXTRA_MODULE_URL].urls if "fpp" in url]


async def test_card(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, hass_client_no_auth
) -> None:
    first_entry = await add(hass, fpp)
    second_entry = await add(hass, second)
    (url,) = card_urls(hass)
    assert "?v=" in url

    client = await hass_client_no_auth()
    response = await client.get(url)
    assert response.status == 200
    text = await response.text()
    assert 'customElements.define("fpp-card"' in text
    assert 'customElements.define("fpp-ports-card"' in text
    # Kept out of long-term caches, or an update would not arrive
    assert "max-age" not in response.headers.get("Cache-Control", "")

    # It stays for as long as there is a controller.
    await hass.config_entries.async_unload(first_entry.entry_id)
    assert card_urls(hass) == [url]
    await hass.config_entries.async_unload(second_entry.entry_id)
    assert card_urls(hass) == []
    await hass.config_entries.async_setup(first_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert card_urls(hass) == [url]
