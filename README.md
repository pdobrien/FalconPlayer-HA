# FalconPlayer-HA: Falcon Player (FPP) for Home Assistant

Run your [Falcon Player](https://github.com/FalconChristmas/fpp) light show from Home Assistant. Start playlists, see what plays next, test your lights, and see at a glance when a controller has a problem. Add as many controllers as you have, whether they are players or remotes.

![The dashboard card during a show, on a computer and on a phone](docs/card.png)

- **A dashboard card that comes with it.** The song and its progress, what is up next, volume and brightness, your power switches, automations and cameras, and the health of every controller. It fits a phone and fills a wide screen, and you choose what is on it. There is nothing else to install.
- **A map of your wiring.** A second card shows every controller, port and receiver with the props that are plugged in there, their pixels and their current. Test or turn off any of them right there.
- **Full control.** Start playlists or single sequences, repeat, pause, skip, or stop after the current song. Press your command presets, or run any FPP command with a form that lists the choices.
- **Light testing.** Test all lights, one port or one model, and step through them with your phone outside.
- **Problems you would miss from inside.** Tripped fuses, remotes that do not play along, FPP's own warnings, and pending restarts and updates, next to the temperature and voltage of each controller.
- **Ready before the show starts.** Half an hour before, or whenever you like, it checks that every controller is up and has the files it needs, and tells your phone.
- **Remote Falcon, PulseMesh and Tailscale.** See whether they are connected, what visitors request and like most, and get a message on your phone when visitors would notice a problem.
- **Made for automations.** The same values are entities, the schedule is a calendar, and there are actions for playlists, tests and commands.
- **Easy to set up.** Controllers are discovered on your network, and each one also finds the others it knows through MultiSync. Everything stays local, unless you add a Remote Falcon API token. If FPP and Home Assistant share an MQTT broker, changes show up almost at once.

This is an unofficial community project. It is not made or endorsed by the teams of Falcon Player, Remote Falcon, PulseMesh or Tailscale.

## Requirements

- Home Assistant 2026.5.2 or later
- FPP 8.5 or later. Used with FPP 10.5.1 on PocketBeagle 2 and BeagleBone Black, and checked against the source of 8.5 and 9.5.3.

Falcon, Kulp and other pixel controllers work when they run FPP themselves. Controllers with their own firmware, such as a Falcon F16V4, are not supported.

## Installation

[![Open this repository in your Home Assistant Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=pdobrien&repository=FalconPlayer-HA&category=integration)

1. Select the button above, or add `https://github.com/pdobrien/FalconPlayer-HA` by hand: under **Settings > Marketplace** with **Add from link**, or before Home Assistant 2026.11 as a custom repository in HACS.
2. Download the integration and restart Home Assistant.
3. Go to **Settings > Devices & services**. Your controllers appear as discovered. If one does not, select **Add integration**, search for **Falcon Player**, and enter its address.

To install without either store, copy `custom_components/fpp` to the `custom_components` folder of your configuration and restart.

If the controller's web page has a password, you are asked for it.

## Instant updates with MQTT (optional)

Without MQTT, changes show up within 10 seconds. You can change that interval in the integration's options.

For instant updates, connect FPP to the broker that Home Assistant uses:

1. In FPP, open **Status/Control > FPP Settings > MQTT**.
2. Enter the broker's host, port, username and password. A topic prefix is optional.
3. Leave the publish frequencies at 0. They are not needed.
4. Restart FPPD when FPP asks for it.

The integration reads the topic from FPP, so there is nothing to set in Home Assistant. No FPP plugin is needed.

## What you get

Each controller is one device.

| Entity | What it is for |
| --- | --- |
| Media player | Play, pause, stop, skip, volume, pick a playlist, browse playlists and sequences |
| Status, Playlist, Sequence, Media file | What is playing |
| Next scheduled playlist, Next scheduled start | What FPP's scheduler does next |
| Next item | The next song of the running playlist, after shuffling. Unknown when FPP still has to shuffle, or when the show ends first |
| Scheduled end | When the schedule ends the running show |
| Show check, Check show now | Whether everything is ready for the next show, see below |
| Shows | A calendar with the shows of the next weeks, which can also trigger automations |
| Out of step | On a remote: turns on when it does not play what its player plays, for 30 seconds or longer |
| Playing | A simple on/off for automations |
| Stop after current item, Stop after loop | Buttons for a graceful end |
| Preset … | A button for each command preset |
| Test lights, Test which lights, Test pattern, Test brightness | Light testing, see below |
| All Lights Off | Blanks all lights once |
| Brightness | The level of the `fpp-brightness` plugin, if it is installed |
| Brightness of all controllers | On a player: one level for the player and its remotes, see [below](#brightness-of-all-controllers) |
| Port fuses, Total current | On boards that measure this. Port fuses lists the ports that tripped |
| Warnings, Power supply, Restart needed, FPP update, FPP service, Scheduler | Problems and health |
| Wi-Fi signal | On controllers with Wi-Fi, in dBm. The `quality` attribute has FPP's word for it: excellent, good, fair or weak. Short dips are left out, so a real change takes a few minutes to show |
| Storage used, CPU temperature, and what your cape measures | Diagnostics, with long-term statistics |
| Restart FPP service | Restarts the player. This stops a running show |
| Reboot, Start next scheduled item, CPU usage, Memory usage, MQTT | MQTT shows whether FPP reaches its broker, and is unknown when FPP does not use one |
| Check pixels, Pixels | On boards that measure the current: counts the pixels that respond, and turns on when some do not. See [below](#check-pixels) |
| Power and current of each port | Turning a port on also resets its fuse |
| Remote Falcon, PulseMesh, Tailscale | Whether each one is connected and works. The `problems` attribute tells what is wrong. Only with the plugin installed |
| Song request | An event for each song that visitors choose, see below |
| Requested songs today | How many of those songs went to FPP |
| Most requested song | The one that played most often this season because visitors chose it. The attributes have the top ten of today and of the season |
| Songs waiting, Viewer control | The requests or votes, and a switch to turn requests off. Needs a Remote Falcon API token |
| A button for each other FPP command without arguments | Includes those of plugins such as Remote Falcon. Under *Configuration* on the device page |

Everything is enabled, except for a few that you can enable yourself:

- **Shut down**, because only someone at the controller can turn it on again
- **Switch To Player Mode** and **Switch To Remote Mode**, because they take a show apart
- Power and current of ports that have no pixels set up in FPP

Current sensors change often during a show. If your database grows too fast, disable some or raise the update interval.

Titles and artists come from the tags of your media files. A file without tags shows its name.

A controller in remote mode follows its player. Its media player only offers the volume, and it has no playlist, schedule or stop entities. Out of step needs both to be in Home Assistant, with an update interval of 30 seconds or less. Start playlists on the player.

## Dashboard card

Edit a dashboard, select **Add card**, and choose **Falcon Player**. If it is not in the list after installing or updating, reload the page in your browser.

The card is made of blocks. Each has a title that opens and closes it, with a short summary next to it, and your browser remembers which ones you closed.

- **Show and problems** is always on top. It has the song, the string of lights that shows how far it is, and everything that is wrong: tripped fuses, warnings, remotes that do not play along, and lost connections. Select a problem to go to its controller.
  - **Up next** opens to the running playlist, in the order FPP shuffled it. Songs that visitors request through Remote Falcon only show once FPP plays them, unless you add an API token (see below).
  - **Next show** opens to the shows of the next seven days. While nothing plays, **Start early** starts the next one now, and it still ends when it was scheduled to.
  - You see whether everything is ready for the next show, and what is not. **Check now** looks right away.
- **Play** starts a playlist or a single sequence, and you choose whether it repeats. **Stop** asks whether to stop now, after this item, or after this loop. **Extend** makes a show of the schedule longer, for tonight only (see [below](#a-longer-show)). During a show, **Repeat** is about the running playlist, if your FPP version can change that while playing. Volume, brightness (of all controllers when more than one has the plugin) and your command presets are here too, except the presets that FPP runs by itself, such as *FPPD_STARTED*.
- **Switches** are the switches and lights you choose, such as those of your power supplies.
- **Automations** are the ones you choose. Turn them on or off, and see when they last ran. **Run now** also works while one is disabled, and skips its conditions. During a show it asks again. Turning one off does not stop it when it is already running.
- **Cameras** shows as many cameras and image entities as you like. The pictures are new every 10 seconds, or every 3 seconds while lights are on. Select one for the live view. With an odd number, the first one is large.
- **Controllers** lists each one with its highest temperature, lowest voltage, total current and Wi-Fi signal. A weak signal, -70 dBm or lower, is a problem. **Open FPP** opens its own page in a new tab. Open a controller for its problems, a restart button when FPP needs one, and its processor, memory and storage use. Below that are the ports with the props that are plugged in there. On boards that measure it, you also see the current of each port, with a switch for its power, and on others the number of pixels. When several controllers have the brightness plugin, each one also has its own level here. FPP turns the ports on when the lights start and off when they stop, so a port you switch off comes back with the next show. Switching a port with a tripped fuse on resets the fuse. When you know that a warning of FPP is harmless, choose **Ignore** next to it. It no longer counts as a problem on that controller, also when the numbers in it change. To take that back, choose **Stop ignoring**, or use the options of that controller's integration entry.
- **Plugins** has Remote Falcon, PulseMesh and Tailscale, if they are installed. Open Remote Falcon to see what waits and what visitors choose most, allow or stop requests, clear them, or restart the listener.
- **Test lights** has arrows that walk along the ports and models, which is handy outside with a phone.
- **Run command** has all commands of a controller, also those of its plugins, with a form for each. It shows what FPP answers. The only exceptions are commands made of other commands, such as *If*.
- **Logs** tells what happened during the show, the newest first: the songs, what visitors asked for, commands, and everything that went wrong with FPP, the Wi-Fi, Remote Falcon, PulseMesh or Tailscale. Choose one of them, or only the problems. See [Logs](#logs).

![An opened controller with its ports, a light test, and the form of a command](docs/sections.png)

The blocks fill up to four columns when the card has the room. In a dashboard with sections, edit the section and make it wider: a card in a section of two columns gets two columns itself. On a phone, everything stays below each other.

In the card's settings, choose the switches, automations and cameras, and drag the blocks into the order you like or take some out. You can also add the card more than once, each with other blocks, to put them anywhere on your dashboard. With a weather entity, the card tells the weather, and with hourly forecasts also the chance of rain or snow and the wind during the show.

In YAML, everything is optional:

```yaml
type: custom:fpp-card
entity: media_player.fpp  # the player; found by itself when left out
name: Christmas lights
blocks:  # in this order; all of them when left out
  - show
  - play
  - switches
  - automations
  - cameras
  - controllers
  - plugins
  - test
  - commands
  - logs
power:  # switches and lights
  - switch.porch_lights
automations:
  - automation.turn_on_the_power_supplies
cameras:  # also image entities, or an address such as /local/yard.jpg
  - camera.front_yard
weather: weather.home
queue: true  # up next
schedule: true  # next show
check: true  # whether everything is ready for it
playlists: true  # start playlists and sequences
presets: true
levels: true  # volume and brightness
```

## Ports card

A second card, **Falcon Player ports**, shows what is plugged in where: every controller, its ports, and the props on each port in the order FPP has them, with the number of pixels of each prop, port and controller. It is also made for setting up and finding faults, on your phone next to the controller.

![Three controllers with their ports, receivers and props, while one port is tested](docs/ports.png)

- **Test** any prop, port, receiver or whole controller with the light bulb next to it. A bar at the bottom has the pattern and brightness, which you can change during the test, and arrows that go to the next prop or port. One test runs at a time. During a show, the card asks again first.
- **Turn off** a port or prop with the power button, for example when a prop is damaged. It stays dark during the show, while everything else on the port plays on, until you turn it on again. A test still lights it.
- **Current** is shown for each port, receiver and controller, on boards that measure it. During a test it is read every 2 seconds. When a fuse trips, the power button of that port resets it.
- **Check pixels** counts the pixels that respond, on boards that measure current, and tells in which prop a port breaks. See [below](#check-pixels).
- **Find a prop or port** shows only what fits, for example `arch` or `port 45`.
- Ports on receivers, also called remotes, are grouped by receiver. When several smart receivers share a cable, each has its own letter, as in FPP: port 45B is the first port of receiver B on the cable of ports 45 to 48.
- A large prop with several strings, which xLights names *Tree-str-1*, *Tree-str-2* and so on, counts as one prop. Its first string tells how many pixels it has in all.
- Controllers that are off are there too, as they were the last time. A new controller has to be on once.

The names and pixels come from the string setup in FPP, which xLights fills in when you upload the outputs. LED panels, DMX and other outputs are not shown.

The card uses all the width it gets, with one column on a phone and more on a wide screen. When there is room for more columns than you have controllers, the longest ones get several. In a dashboard with sections, edit the section and make it wider.

What to know about turning things off:

- Home Assistant remembers it and tells FPP again when a controller restarts. This can take a minute after a controller starts.
- The check before the show mentions what is off.
- A dark prop still has power. On boards with electronic fuses, turning off a whole port also cuts its power, but FPP turns that on again when the lights start. The port then stays dark. So unplug the power supply before you work on the wiring.
- While something is off, FPP keeps sending data, also when nothing plays.

In YAML, everything is optional:

```yaml
type: custom:fpp-ports-card
name: Ports and props
controllers:  # device IDs, easier to pick in the card's settings; all of them when left out
  - 0123456789abcdef0123456789abcdef
controls: true  # the buttons to test and turn off
```

### Check pixels

On a board that measures the current of its ports, FPP can find the last pixel of a port that responds. Select **Check pixels** below a controller on the ports card, or press its *Check pixels* button entity. When fewer pixels respond than are set up, you see where: *412 of 522 pixels respond. It breaks in Wreath, after pixel 316.*

![A port where not all pixels respond, and the prop where it breaks](docs/pixels.png)

- It takes minutes, and lights come on. It does not start during a show or less than 10 minutes before one, and it stops for a show that starts anyway.
- Some differences are fine, for example when part of a prop gets its power from another supply, which the board cannot measure. Select **This is normal**, and you only hear about that port when it changes.
- A difference of one or two pixels does not count. One dark pixel with working ones behind it is not found.
- The binary sensor *Pixels* turns on when something is wrong, with the `problems` and when they were `counted`. The check before the show mentions them too.
- Ports that go to a receiver only count when the receiver reports its current to FPP.
- Before FPP 10.4, ports with more than 490 pixels are left out, because FPP stops counting there.

If your controllers have power during the day, this counts them each morning:

```yaml
triggers:
  - trigger: time
    at: "10:00:00"
actions:
  - action: button.press
    target:
      entity_id: button.fpp_check_pixels
```

## Check before the show

![The check before the show, and Remote Falcon with waiting requests](docs/ready.png)

Before each scheduled show, the integration checks:

- Every controller can be reached and runs FPP: the player and the remotes that Home Assistant knows.
- The schedule is on, and the playlist exists.
- The player and every remote have the sequences of the playlist, and of the one for Remote Falcon.
- No fuse has tripped, and no light test is still running.
- Remote Falcon and PulseMesh work, if you use them.

It starts 30 minutes before the show. Change that in the options of your player's integration entry, under **Show check and messages**, for example to 15 if that is when your controllers get power. 0 turns it off. Controllers get three minutes to start before they count as a problem. After that, the check goes on every minute until the show starts, so you also hear when something is solved or breaks. A new problem has to last three minutes, because controllers that restart go through several. The last look, a minute and a half before the show, tells anything that is different.

The controllers can be off the rest of the time. Home Assistant remembers the schedule, so it also notices when the player does not turn on. After changing the schedule in FPP, leave the player on for a minute.

FPP's own warnings, weak Wi-Fi, a weak power supply, a needed restart and ports or props that you turned off are mentioned, but do not count as a problem. Shows that follow each other count as one.

**Show check** is *Ready*, *Not ready* or *Checking*, with the details in its attributes. Each result worth a message is also the event `fpp_show_check`. It can also send [messages to your phone](#messages-on-your-phone).

## Remote Falcon, PulseMesh and Tailscale

If your player has the plugin of [Remote Falcon](https://remotefalcon.com) or [PulseMesh](https://pulsemesh.io), or a controller has that of [Tailscale](https://github.com/ChonLee/fpp-tailscale), there is nothing to set up. The integration finds it within five minutes and watches:

- **Remote Falcon:** whether the plugin's listener runs, reaches Remote Falcon and can ask for requests, and whether FPP accepted the last song. This needs a version of the plugin with a status page.
- **PulseMesh:** whether the Connector runs and is connected, and whether MultiSync, which it needs, is on. With version 2 of the Connector, you also see why PulseMesh refuses a connection, whether phones can stay in step, and which songs they cannot play yet. How many people are listening is only on [pulsemesh.io](https://pulsemesh.io/dashboard), because PulseMesh has no way for other programs to ask.
- **Tailscale:** whether each controller is connected, needs someone to sign in or waits for approval, and whether a route can cut it off from your network. It is checked every minute, and every five minutes during a show. The card links to the name of each controller in Tailscale, which also works away from home. Problems show on the card, but do not count for the check before the show or its messages, because the show runs without it. The link to sign in and the name of your account are never read into Home Assistant.

The pictures of these plugins on the card come from your own controller.

A problem is reported when it is still there at the next check, 10 seconds later during a show and 30 seconds later the rest of the time.

The plugin asks Remote Falcon for a song a few seconds before the current one ends, so that is when you hear about it. To see requests and votes as visitors make them, add an API token. That also:

- makes **Up next** show the request that plays next, and adds the **Viewer control** switch
- tells how many requests can wait, how many songs are on offer, and which take a break because they just played
- shows the artwork of songs that have an image in Remote Falcon
- warns when the viewer page shows another song than the one that plays, for a minute or longer

To set it up:

1. In the [Remote Falcon control panel](https://remotefalcon.com/control-panel), open **Account Settings**, then **Account**, and request API access.
2. Copy the access token. The secret key is only shown right after you select **Refresh Secret**, and other things that use the old secret stop working then.
3. In Home Assistant, open the options of your player's integration entry, select **Remote Falcon**, and enter both.

This is the only part of the integration that uses the internet. It reads your show from Remote Falcon every 10 seconds during a show and every minute the rest of the time. What identifies visitors is not kept. Artwork comes from wherever the image is.

The most requested songs count from when you install this, with or without a token. Only songs that played count. After 60 days without requests, a new season starts.

## Messages on your phone

The integration can send them by itself. Open the options of your player's integration entry, select **Show check and messages**, and choose who gets them: phones with the Home Assistant app, or anything else that Home Assistant can send messages to. Then switch each kind on or off:

- Everything is ready for the show, or something is wrong, from the check before it. **Check show now** sends one right away, which is a good way to try it. While the automatic check is busy, close to the show, only the card shows the result when you select it.
- Problems during the show, and when they are solved: tripped fuses, controllers that drop out or do not play along, FPP that stopped, and a lost connection to Remote Falcon or PulseMesh. Only what lasts longer than a minute counts, and turning everything off after the show is no problem. What happens a second time during the same show is told once more, and from then on only when it lasts 10 minutes.
- Song requests, with a least time between messages. With a Remote Falcon API token, you hear about them when a visitor asks, and otherwise when the song is about to play.

### Your own automations

To change the wording, or to do something else than send a message, start from a blueprint. Turn off the same messages in the options then, or you get them twice:

- [Tell me whether the show is ready](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fpdobrien%2FFalconPlayer-HA%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Ffpp%2Fshow_check.yaml): the result of the check before the show, also when everything is fine, unless you turn that off.
- [Tell me about problems](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fpdobrien%2FFalconPlayer-HA%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Ffpp%2Fproblem_alert.yaml): what goes wrong during a show, and when it is solved, unless you turn that off. It uses the event `fpp_show_problem`, with the `problems`, whether they are `solved`, and the `device_id` and `name` of the player. If you imported it before version 0.11.0, import it again: the old one sends a message for each sensor.
- [Tell me about song requests](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fpdobrien%2FFalconPlayer-HA%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Ffpp%2Fsong_request.yaml): when a visitor asks, or when the song is about to play, with a least time between messages. If you imported it before version 0.11.0, import it again: the old one misses requests while the player cannot be reached.

## Logs

![Everything that happened during a show, and only the problems](docs/logs.png)

The **Logs** block of the card shows the current or last show, from half an hour before it started. **Show earlier** adds the rest of the last three days.

Home Assistant reads the logs of the player and its remotes every minute during a show, every five minutes the rest of the time, and every 15 seconds while you look at them. It keeps what matters, so you can still see it when the controllers are off. Most lines are left out, because they are of no use to you, and the others are put in plain words. The same problem within ten minutes is one line that tells how often it happened. **All logs in FPP** leads to the complete files.

FPP's logs also contain links to sign in to Tailscale, email addresses, network addresses and keys. These are taken out before anything is kept or shown.

## Testing lights

On the device page, choose **Test which lights** (all, a port or a model) and a **Test pattern**, then turn on **Test lights**. While the test runs, change either one to move on to the next port or model.

Ports are listed with the props that FPP has on them, such as *Port 45B: Tree 5*, and smart receivers have their letter. The brightness that is set for each string in FPP still applies.

A test is drawn over the show and runs until you stop it. In automations, use `fpp.test_lights`, which can stop by itself:

```yaml
action: fpp.test_lights
target:
  entity_id: media_player.fpp
data:
  ports: 1, 2, 45B
  pattern: white
  duration: "00:05:00"
```

Leave out `ports` and `models` to test everything. `fpp.stop_test` ends a test.

## Brightness of all controllers

With the `fpp-brightness` plugin on a player and at least one of its remotes, the player has one more number: *Brightness of all controllers*. On the card, it takes the place of the player's own brightness.

It shows the level of the brightest controller, and the others keep their difference. If the levels are 100, 60 and 80 and you choose 50, they become 50, 30 and 40. When you go back to 100, they are 100, 60 and 80 again, also after it was at 0.

To make one controller brighter or darker than the others, change its own *Brightness*, which is on its device page and in the opened controller on the card. That is the new difference from then on.

A remote that is off gets its level when it is back. The plugin remembers the levels when a controller restarts.

This example dims the show at 9 PM:

```yaml
triggers:
  - trigger: time
    at: "21:00:00"
actions:
  - action: number.set_value
    target:
      entity_id: number.fpp_brightness_of_all_controllers
    data:
      value: 60
```

## A longer show

People are still coming, and the show is about to end. Select **Extend** next to **Stop** on the card, and choose how much longer. You first see everything that moves, with its new time.

![The card with the times that move when the show runs 30 minutes longer](docs/extend.png)

This is for one evening, up to two hours. What moves with the end of the show:

- **The entries of FPP's schedule** up to two hours after the show, such as turning requests off, *All Lights Off* or *Shutdown*. FPP does this itself, and your schedule stays as it is.
- **The automations you choose** under **After the show** in the options of the player, such as those that turn off the power of the controllers or turn on the lights of your house. They need a trigger with a fixed time. On such an evening, the automation is disabled for a minute around its usual time, and runs later, if its conditions are met then. On every other evening this does nothing to it, so it also runs without this integration.

If the schedule already turned Remote Falcon requests off for the end of this show, they go on again, and off at the later time. This needs an API token (see [Remote Falcon](#remote-falcon-pulsemesh-and-tailscale)).

**End as usual** takes it back.

What to know:

- Extend a show while it plays. Once FPP finishes the last song, it is too late.
- You can extend again, or go back with **End as usual**, but only until the first entry of FPP's schedule would have run without this. After that, FPP would forget those entries, and your controllers would stay on. So when in doubt, choose more time at once.
- Nothing can move past midnight, for the same reason.
- FPP keeps this in memory. When FPP restarts or you save its schedule in the meantime, look at your controllers before you turn off their power.

`fpp.extend_show` does the same in an automation or script:

```yaml
action: fpp.extend_show
target:
  entity_id: media_player.fpp
data:
  minutes: 30
```

## Models as lights

Turn on **Add a light for each model** in the integration's options to get an RGB light for every model, with FPP's and WLED's effects. Use it for a porch light color or for lighting outside the season. The light is drawn over the show until you turn it off.

FPP does not report the color of a model, so Home Assistant shows the last one it set. Models with a comma in their name are left out.

## Actions

All actions target the media player, so you can address several controllers, an area or a label at once.

```yaml
# Start a playlist unless it is already playing
action: fpp.start_playlist
target:
  entity_id: media_player.fpp
data:
  playlist: Christmas Show
  repeat: true
  if_not_running: true
```

```yaml
# End the show nicely: now, after_item or after_loop
action: fpp.stop_playlist
target:
  entity_id: media_player.fpp
data:
  when: after_item
```

```yaml
# Run any FPP command, including those from FPP plugins
action: fpp.run_command
target:
  entity_id: media_player.fpp
data:
  command: Brightness Fade
  arguments:
    brightness: 50
    duration: 30
```

Give arguments by name, as above, and FPP's defaults fill in the rest. A list in FPP's order works too, and is needed for commands whose arguments depend on an earlier one, such as `Overlay Model Effect`. `fpp.get_commands` returns every command a controller supports, with its arguments. Try it under **Developer tools > Actions**.

### Example: tell me when a fuse trips

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.fpp_port_fuses
    to: "on"
actions:
  - action: notify.notify
    data:
      message: >-
        Fuse tripped:
        {{ state_attr('binary_sensor.fpp_port_fuses', 'tripped_ports') | join(', ') }}
```

### Example: stop the show when it gets windy

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.wind_speed
    above: 30
conditions:
  - condition: state
    entity_id: binary_sensor.fpp_playing
    state: "on"
actions:
  - action: fpp.stop_playlist
    target:
      entity_id: media_player.fpp
    data:
      when: after_item
```

## Good to know

- FPP's scheduler keeps running. If it is in a scheduled period, it can start a playlist again after you stop one.
- On Wi-Fi, a missing answer now and then is normal. A controller becomes unavailable when it does not answer for about 30 seconds.
- An IP address that your router reserves for the controller is the most reliable. A name that ends in *.local* works too: when it cannot be looked up for a moment, the last address is used.
- Turn your controllers off as you like. Home Assistant finds them again within a minute or two after they start.

## Problems?

Download the diagnostics from the device page and attach them to an [issue](https://github.com/pdobrien/FalconPlayer-HA/issues). The controller's address, password and ID are removed, and so are its address and name in Tailscale, and Remote Falcon's token and secret. Playlist names and warnings are not, so look them over first.

## Development

```sh
uv venv --python 3.14
uv pip install -r requirements_test.txt
uv run --no-project pytest
```

The tests run against a small server that answers like FPP does, in `tests/fake_fpp.py`.

## License

[MIT](LICENSE)
