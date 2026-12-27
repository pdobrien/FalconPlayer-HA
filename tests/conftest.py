"""Fixtures."""

from collections.abc import AsyncGenerator

from homeassistant.core import HomeAssistant
import pytest

from custom_components.fpp import coordinator, extend, plugins, songs
from custom_components.fpp.const import DOMAIN

from .fake_fpp import FakeFpp
from .harness import MockConfigEntry


@pytest.fixture(autouse=True)
def _integration(
    monkeypatch: pytest.MonkeyPatch,
    socket_enabled,
    enable_custom_integrations,
    mock_zeroconf,
):
    """Load this integration, and let it reach the fake controllers."""
    monkeypatch.setattr(songs, "PAUSE", 0)
    monkeypatch.setattr(extend, "LOOK_DELAY", 0)
    monkeypatch.setattr(coordinator, "RETRY_DELAY", 0)
    monkeypatch.setattr(plugins, "CONFIRM_DELAY", 0)


@pytest.fixture
async def fpp() -> AsyncGenerator[FakeFpp]:
    fake = FakeFpp()
    await fake.start()
    yield fake
    await fake.stop()


@pytest.fixture
async def second() -> AsyncGenerator[FakeFpp]:
    fake = FakeFpp("Garage", "M3-2000")
    fake.mode = "remote"
    await fake.start()
    yield fake
    await fake.stop()


async def add(hass: HomeAssistant, fake: FakeFpp, **kwargs) -> MockConfigEntry:
    """Set up an entry for a fake controller."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=fake.name,
        unique_id=fake.uuid,
        data={"url": fake.url, **kwargs.pop("data", {})},
        minor_version=2,
        **kwargs,
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry
