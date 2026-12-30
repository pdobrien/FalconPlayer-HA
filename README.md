# FalconPlayer-HA: Falcon Player (FPP) for Home Assistant

Run your [Falcon Player](https://github.com/FalconChristmas/fpp) light show from Home Assistant. Start playlists, see what plays next, test your lights, and see at a glance when a controller has a problem. Add as many controllers as you have, whether they are players or remotes.

![The dashboard card during a show, on a computer and on a phone](docs/card.png)

- **A dashboard card that comes with it.** The song and its progress, what is up next, volume and brightness, your power switches, automations and cameras, and the health of every controller. It fits a phone and fills a wide screen, and you choose what is on it. There is nothing else to install.
- **A map of your wiring.** A second card shows every controller, port and receiver with the props that are plugged in there, their pixels and their current. Test or turn off any of them right there.
- **Full control.** Start playlists or single sequences, repeat, pause, skip, or stop after the current song. Press your command presets, or run any FPP command with a form that lists the choices.
- **Brightness that follows the daylight.** Bright while it is still light outside, then gradually dimmer. By the sun, or by your own light sensor.
- **Weather alerts.** A message on your phone when rain, snow, or wind and gusts above your limit are in the forecast for the next 24 hours.
- **Light testing.** Test all lights, one port or one model, and step through them with your phone outside.
- **Problems you would miss from inside.** Tripped fuses, remotes that do not play along, FPP's own warnings, and pending restarts and updates, next to the temperature and voltage of each controller.
- **Ready before the show starts.** Half an hour before, or whenever you like, it checks that every controller is up and has the files it needs, and tells your phone.
- **Remote Falcon, PulseMesh and Tailscale.** See whether they are connected, what visitors request and like most, with the song names and artwork of your viewer page, and get a message on your phone when visitors would notice a problem.
- **Made for automations.** The same values are entities, the schedule is a calendar, and there are actions for playlists, tests and commands.
- **Easy to set up.** Controllers are discovered on your network, and each one also finds the others it knows through MultiSync. Everything stays local, unless you add a Remote Falcon API token. If FPP and Home Assistant share an MQTT broker, changes show up almost at once.

This is an unofficial community project. It is not made or endorsed by the teams of Falcon Player, Remote Falcon, PulseMesh or Tailscale.

**[Read the documentation in the wiki](https://github.com/pdobrien/FalconPlayer-HA/wiki)**

## Requirements

- Home Assistant 2026.5.2 or later
- FPP 9.5 or later. Used with FPP 10.5.1 on PocketBeagle 2 and BeagleBone Black, and tested with 9.5.3 and 10.5.1. If a controller runs an older version, update it first.

Falcon, Kulp and other pixel controllers work when they run FPP themselves. You can also [add those without FPP](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers), such as a Falcon F16V4 or a Genius, to see whether they are there and fine. [WLED boards](https://github.com/pdobrien/FalconPlayer-HA/wiki/WLED) work through Home Assistant's own integration. Both are experimental, and have not been tested on real hardware yet. See [Tested versions](https://github.com/pdobrien/FalconPlayer-HA/wiki/Tested-versions).

## Installation

[![Open this repository in your Home Assistant Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=pdobrien&repository=FalconPlayer-HA&category=integration)

1. Select the button above, or add `https://github.com/pdobrien/FalconPlayer-HA` by hand: under **Settings > Marketplace** with **Add from link**, or before Home Assistant 2026.11 as a custom repository in HACS.
2. Download the integration and restart Home Assistant.
3. Go to **Settings > Devices & services**. Your controllers appear as discovered. If one does not, select **Add integration**, search for **Falcon Player**, and enter its address.

To install without either store, copy `custom_components/fpp` to the `custom_components` folder of your configuration and restart.

If the controller's web page has a password, you are asked for it. More about installing, updating and MQTT is under [Installation](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation).

## Dashboard card

Edit a dashboard, select **Add card**, and choose **Falcon Player**. If it is not in the list after installing or updating, reload the page in your browser. In the card's settings, you choose the blocks and their order, and your switches, automations and cameras.

![An opened controller with its ports, a light test, and the form of a command](docs/sections.png)

[Everything on the dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card)

## Ports card

The second card, **Falcon Player ports**, shows what is plugged in where. Test or turn off any prop, port or receiver, see the current, and find out where a string breaks.

![Three controllers with their ports, receivers and props, while one port is tested](docs/ports.png)

[Everything on the ports card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card)

## Documentation

| | |
| --- | --- |
| [Options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options) | Every setting of the integration |
| [Check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) | Know that everything is ready while there is still time to fix it |
| <a name="messages-on-your-phone"></a>[Messages on your phone](https://github.com/pdobrien/FalconPlayer-HA/wiki/Messages-on-your-phone) | What you can hear about, and blueprints to change it |
| [Weather alerts](https://github.com/pdobrien/FalconPlayer-HA/wiki/Weather-alerts) | Rain, snow and wind a day ahead, and which forecasts to use |
| <a name="a-longer-show"></a>[Start and end of a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-and-end-of-a-show) | Another start or end, for one evening or for good, with everything around the show |
| [Skip a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Skip-a-show) | One evening without a show, and without what comes before and after it |
| <a name="brightness-of-all-controllers"></a>[Brightness](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness) | Link the brightness and volume of your controllers, and dim the lights when it gets dark |
| [Other controllers](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers) | Falcon, Genius, Baldrick and others without FPP: whether they are there and fine (experimental) |
| [WLED boards](https://github.com/pdobrien/FalconPlayer-HA/wiki/WLED) | Boards that FPP sends the show to: whether they are there, their Wi-Fi and their power (experimental) |
| [Show history](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history) | Every show of the season: what played, how often, and what went wrong |
| [Logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs) | What happened during the show |
| [Remote Falcon and other plugins](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins) | Requests, PulseMesh and Tailscale |
| [Check pixels](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-pixels) | Find where a string breaks |
| [Testing lights](https://github.com/pdobrien/FalconPlayer-HA/wiki/Testing-lights) | By port, by model, or everything |
| [Models as lights](https://github.com/pdobrien/FalconPlayer-HA/wiki/Models-as-lights) | Control one model with a color or an effect |
| [Entities](https://github.com/pdobrien/FalconPlayer-HA/wiki/Entities) | Everything you get for each controller |
| [Actions and events](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events) | For your automations, with examples |
| [Tested versions](https://github.com/pdobrien/FalconPlayer-HA/wiki/Tested-versions) | Which versions of FPP and of other controllers this was built against |
| [Troubleshooting](https://github.com/pdobrien/FalconPlayer-HA/wiki/Troubleshooting) | When something does not work as you expect |

## Problems?

Look at [Troubleshooting](https://github.com/pdobrien/FalconPlayer-HA/wiki/Troubleshooting) first. If that does not help, download the diagnostics from the device page and attach them to an [issue](https://github.com/pdobrien/FalconPlayer-HA/issues). The controller's address, password and ID are removed, and so are its address and name in Tailscale, and Remote Falcon's token and secret. Playlist names and warnings are not, so look them over first.

## Development

```sh
uv venv --python 3.14
uv pip install -r requirements_test.txt
uv run --no-project pytest
```

The tests run against a small server that answers like FPP does, in `tests/fake_fpp.py`.

The pages of the wiki are in the folder `wiki`, and go to the wiki by themselves with each push to `main`. So change them here, because edits on the wiki itself are overwritten.

## License

[MIT](LICENSE)
