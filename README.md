<!-- ha-marketplace:exclude-start -->
# Falcon Player (FPP) Show Control for Home Assistant
<!-- ha-marketplace:exclude-end -->

Tired of having to use 4 different apps and 5 websites to run your holiday light show?  Manage your whole FPP-based show from Home Assistant!  Key features:
- **All-in-one HA integration.** No external dependencies.  Works with every controller that runs [Falcon Player](https://github.com/FalconChristmas/fpp), understands players, remotes, and receivers.
- **Dashboard cards** are built in so you can be up and running fast.  See your show status at a glance, including camera views, and take action when needed.
- **Understands your show**, including HA automations, switches, and outlets, and FPP schedules.
- **Automates** things like pre-show checks, starting and stopping a show early or late, and weather alerts.
- **Integrates** with popular FPP plugins like Remote Falcon, PulseMesh, Announcement Assistant, and Brightness Control for centralized control, monitoring, and alerting.
- **Get alerts** when someone requests a song via Remote Falcon - don't wait for analytics the next day!
- **Adjust your pixel brightness** on the fly based on the sun's position or the actual measured luminosity.
- **Map and test your props** with the included Ports & Props dashboard card - every controller, every port, every prop, individually testable.
- **Built for automations.**  Everything is an HA entity, the schedule is a calendar, there are actions for playlists, tests, and every FPP command.
- **PSAs are a tap away.**  If you need to remind viewers to turn off their headlights, or just wish them a Merry Christmas, a tap sends it immediately or after the current song is over.  Or let them play by themselves, every few songs or before the show ends.  Supports sequence-based PSAs as well as Announcement Assistant.
- **Trigger PSAs from sensors.** If you have set up AI detection of people on your lawn, or cars with their headlights on, you can auto-trigger a PSA from Announcement Assistant to remind them to be courteous.
- **Controls more than lights.**  Run your snow, fog and bubble machines with a tap, keep moving heads off for a while, or have a machine wait until your cameras see people or cars.  Your camera detections and weather station can sit right next to the show.
- **Runs locally on your network.**  Self-contained and clean.

![The dashboard card during a show, on a computer and on a phone: the song, PSAs, a snow and a fog machine, sensors, cameras, controllers and plugins](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/card.png)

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
3. Edit a dashboard, select **Add card**, then **By card**, and choose **Falcon Player**. If it is not in the list, reload the page in your browser.
4. If your show also goes to other controllers, the card lists them at the top. Select **Add all**, or choose.

The [initial setup](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation#initial-setup) goes through it step by step: a dashboard with a tab for each of the two cards, what each block is for, and how to arrange them.

If FPP and Home Assistant share an MQTT broker, changes show up almost at once. More about that is under [Installation](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation).

## Dashboard card

Open a controller to see its ports, test its lights, or run a command. In the card's settings, you choose the blocks and their order, and your switches, automations, sensors and cameras.

![Changing the start and end of a show, outlets and automations, the preshow check, and weather alerts](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/more.png)

![An opened controller with its ports, a light test, and the form of a command](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/sections.png)

[Everything on the dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card)

## Ports card

The second card, **Falcon Player ports**, shows what is plugged in where. Test or turn off any prop, port or receiver, see the current, and find out where a string breaks.

![Three controllers with their ports, receivers and props, while one port is tested](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/ports.png)

[Everything on the ports card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card)

## Documentation

| | |
| --- | --- |
| [Initial setup](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation#initial-setup) | A dashboard with both cards, step by step, and what each block is for |
| [Options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options) | Every setting of the integration |
| [Check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) | Know that everything is ready while there is still time to fix it |
| <a name="messages-on-your-phone"></a>[Messages on your phone](https://github.com/pdobrien/FalconPlayer-HA/wiki/Messages-on-your-phone) | What you can hear about, and blueprints to change it |
| [Weather alerts](https://github.com/pdobrien/FalconPlayer-HA/wiki/Weather-alerts) | Rain, snow and wind a day ahead, and which forecasts to use |
| <a name="a-longer-show"></a>[Start and end of a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-and-end-of-a-show) | Another start or end, for one evening or for good, with everything around the show |
| [Skip a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Skip-a-show) | One evening without a show, and without what comes before and after it |
| [PSAs](https://github.com/pdobrien/FalconPlayer-HA/wiki/PSAs) | Short announcements between the songs or over the music, with a tap or by themselves |
| [Effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects) | Snow machines, moving heads and relays: off for a while, on for some minutes, or only while someone is there (experimental) |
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
| [Questions and answers](https://github.com/pdobrien/FalconPlayer-HA/wiki/FAQ) | How to get Home Assistant, what works with your show, how to report a bug or suggest a feature |
| [Troubleshooting](https://github.com/pdobrien/FalconPlayer-HA/wiki/Troubleshooting) | When something does not work as you expect |

## Problems?

Look at the [questions and answers](https://github.com/pdobrien/FalconPlayer-HA/wiki/FAQ) and at [Troubleshooting](https://github.com/pdobrien/FalconPlayer-HA/wiki/Troubleshooting) first. If that does not help, open the **Help** block of the dashboard card and tell what went wrong. It makes a file without your addresses, passwords and tokens, and opens GitHub with the rest filled in. The names of your controllers, songs and playlists stay in the file, so look it over first.

This is an unofficial community project. It is not made or endorsed by the teams of Falcon Player, Remote Falcon, PulseMesh or Tailscale.

<!-- ha-marketplace:exclude-start -->
## Development

```sh
uv venv --python 3.14
uv pip install -r requirements_test.txt
uv run --no-project pytest
```

The tests run against a small server that answers like FPP does, in `tests/fake_fpp.py`.

The pages of the wiki are in the folder `wiki`, and go to the wiki by themselves with each push to `main`. Edits on the wiki itself come back into that folder in the same way.

## License

[MIT](LICENSE)
<!-- ha-marketplace:exclude-end -->
