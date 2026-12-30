<!-- ha-marketplace:exclude-start -->
# Falcon Player (FPP) Show Control for Home Assistant
<!-- ha-marketplace:exclude-end -->

Run your Christmas or Halloween light show from Home Assistant. See what is playing, let it run half an hour longer from the couch, and get a message on your phone when something needs you outside.

It works with every controller that runs [Falcon Player](https://github.com/FalconChristmas/fpp), players and remotes, and finds them on your network by itself. It talks to them directly, and needs no other integration.

![The dashboard card during a show, on a computer and on a phone](docs/card.png)

## What it does

- **A dashboard card, ready to use.** The song and what is up next, volume and brightness, your power switches, automations and cameras, and the health of every controller. It fits a phone and fills a wide screen, and you choose what is on it.
- **For the evenings that are different.** [Start early, end early, or play 15 minutes longer](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-and-end-of-a-show) with two taps, or [skip a night](https://github.com/pdobrien/FalconPlayer-HA/wiki/Skip-a-show). What belongs to the show moves with it: the commands in FPP's schedule, and your automations in Home Assistant.
- **Ready before the show starts.** [Half an hour before](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show), it checks that every controller is up, has its files and has power, and tells your phone while there is still time to fix it.
- **Problems you would miss from inside.** Tripped fuses, remotes that do not play along, weak Wi-Fi, a string that draws less than usual, and FPP's own warnings.
- **A map of your wiring.** A second card shows every controller, port and receiver with the props that are plugged in there. Test or turn off any of them right there, or walk around with your phone and [find where a string breaks](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-pixels).
- **Looks after the weather and the light.** [Alerts for rain, snow and wind](https://github.com/pdobrien/FalconPlayer-HA/wiki/Weather-alerts) a day ahead, and [brightness that follows the daylight](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness).
- **What your visitors do.** Requests, the most popular songs and artwork from [Remote Falcon](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins), and whether PulseMesh and Tailscale are connected.
- **A history of the season.** [Every show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history): what played, how often, and what went wrong.
- **Made for automations.** Everything is an entity too, the schedule is a calendar, and there are actions for playlists, tests and every FPP command.

Everything stays on your own network, unless you add a Remote Falcon API token.

## Requirements

- Home Assistant 2026.5.2 or later
- FPP 9.5 or later, on a Raspberry Pi, BeagleBone or PocketBeagle, also inside pixel controllers such as those from Kulp

Your show also goes to controllers without FPP? The card finds them and [asks whether to add them](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers): Falcon, Genius, Baldrick, [WLED boards](https://github.com/pdobrien/FalconPlayer-HA/wiki/WLED) and more. This is experimental, and has not been tested on real hardware yet. See [Tested versions](https://github.com/pdobrien/FalconPlayer-HA/wiki/Tested-versions).

<!-- ha-marketplace:exclude-start -->
## Installation

[![Open this repository in your Home Assistant Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=pdobrien&repository=FalconPlayer-HA&category=integration)

Go to **Settings > Marketplace**, search for **Falcon Player**, and install **Falcon Player (FPP) Show Control**. You can also select the button above. Before Home Assistant 2026.11, search for it in HACS. To install without either, copy `custom_components/fpp` to the `custom_components` folder of your configuration.
<!-- ha-marketplace:exclude-end -->

## After installing

1. Restart Home Assistant.
2. Go to **Settings > Devices & services**. Your controllers appear as discovered: add all of them. If one is missing, select **Add integration**, search for **Falcon Player**, and enter its address.
3. Edit a dashboard, select **Add card**, and choose **Falcon Player**. If it is not in the list, reload the page in your browser.
4. If your show also goes to other controllers, the card lists them at the top. Select **Add all**, or choose.

If FPP and Home Assistant share an MQTT broker, changes show up almost at once. More about that is under [Installation](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation).

## Dashboard card

Open a controller to see its ports, test its lights, or run a command. In the card's settings, you choose the blocks and their order, and your switches, automations and cameras.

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

This is an unofficial community project. It is not made or endorsed by the teams of Falcon Player, Remote Falcon, PulseMesh or Tailscale.

<!-- ha-marketplace:exclude-start -->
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
<!-- ha-marketplace:exclude-end -->
