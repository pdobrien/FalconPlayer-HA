The [initial setup](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation#initial-setup) goes through this step by step. In short: edit a dashboard, select **Add card**, then **By card**, and choose **Falcon Player**. If it is not in the list after installing or updating, reload the page in your browser.

![The dashboard card during a show, on a computer and on a phone](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/card.png)

The card is made of blocks. Each has a title that opens and closes it, with a short summary next to it, and your browser remembers for each card which ones you closed.

## Current status

It has the song, the string of lights that shows how far it is, and everything that is wrong: tripped fuses, warnings, remotes that do not play along, lost connections, and a [preshow check](#preshow-check) that found something. Select a problem to go to where it is.

- The title, artist and artwork are those of Remote Falcon, if you use it with an API token. In the [settings of the player](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#settings-of-a-controller), you can choose the tags of the media files or the file names instead.
- **Up next** opens to the running playlist, in the order FPP shuffled it. Songs that visitors request through Remote Falcon only show once FPP plays them, unless you add an [API token](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#add-an-api-token).

## Play

- Start a playlist or a single sequence, and choose whether it repeats. During a show, **Repeat** is about the running playlist, if your FPP version can change that while playing.
- **Stop** asks whether to stop now, after this item, or after this loop.
- Your command presets, except those that FPP runs by itself, such as *FPPD_STARTED*.

## PSAs

Short announcements between the songs, such as the radio station to tune to. Play one after the current song or right now, with a tap. They can also [play by themselves](https://github.com/pdobrien/FalconPlayer-HA/wiki/PSAs#play-by-themselves), for example every five songs. With the FPP plugin Announcement Assistant, also over the music. See [PSAs](https://github.com/pdobrien/FalconPlayer-HA/wiki/PSAs).

## Effects

Snow machines, fog, bubbles, moving heads and relays that your show controls. Keep one off, or run it for some minutes. FPP ends that by itself. If one of your models sounds like such a device, the block asks you about it. See [Effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects).

## Show timing

- When a show starts or ends at another time than usual, for once, that is at the top.
- **Extend 15 mins** and **Extend 30 mins** let the show that plays, or the one of today, end that much later, with everything that follows it. Each tap adds more.
- **Skip next show** leaves out the next show, and everything that belongs to it. See [Skip a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Skip-a-show).
- **Next show** tells when that is. Open it for the shows of the next seven days.
- **Start and end** shows both times. Open it to change them, for one evening or for good. The automations and the entries of FPP's schedule around the show move too, and you see all of them with their new times first. See [Start and end of a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-and-end-of-a-show).

This also works while the controllers are off. The automations that move, or are left out, are those under [Automations](#automations). While something plays that FPP's schedule did not start, there is nothing to change here.

## Volume

Next to the title is the volume now. Open the block to change it with the slider, and to [link the controllers](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#choose-how-the-controllers-go-together), so that it is for all of them.

## Brightness

The same for the brightness, if the player has the `fpp-brightness` plugin. Inside is also **Brightness by daylight:** whether the brightness follows the light outside, what it is doing now, and all its settings. Only an administrator can change them. See [Brightness](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness).

## Preshow check

Next to the title is when the next [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) is, and after that whether everything is **Ready**. Open it to see what is wrong, or to look right away with **Check now**. There you also choose:

- whether to check before each show, and how many minutes before it
- who gets [messages](https://github.com/pdobrien/FalconPlayer-HA/wiki/Messages-on-your-phone), and about what: the result of the check, and problems during the show. Messages about Remote Falcon have [their own settings](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#messages)

Only an administrator can change this.

## Weather alerts

The weather now, and rain, snow and wind that are expected in the next 24 hours, also while the block is closed. For the weather now, choose a weather entity in the settings of this card. Open it to see how the weather is during the show, and to choose the limits, the forecasts, the phones and the quiet hours, and to send a test message. Only an administrator can change them. The alerts need a weather integration with a forecast by the hour. See [Weather alerts](https://github.com/pdobrien/FalconPlayer-HA/wiki/Weather-alerts).

## Home Assistant entities

What else belongs to your show: the outlets of the controllers, other switches and lights, and automations. Choose them in the settings of the card.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/entities.png" alt="The outlets of the controllers, other switches, and automations" width="390">

### Controller power

If smart plugs power your controllers, tell which one powers what: open **Outlet assignments**. Several of them can share an outlet. Choose **Permanently powered** for what never goes off. You only have to do this once, also with several cards. You can choose from the **Outlets and switches** in the settings of the card.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/outlets.png" alt="The outlet assignments of controllers, receivers and other things" width="390">

Then a controller without power is no longer a surprise:

- While its outlet is off, the controller is *Off*, and that is not a problem. For five minutes after the outlet goes on, it is *Starting*. After that, a controller that does not answer is *Not reachable*. A restart of Home Assistant does not count as going on.
- The [preshow check](#preshow-check) tells that a controller has no power, and which outlet is off.
- During a show, you still hear about a remote whose outlet is off, because its lights stay dark. When the outlet of the player goes off, the show is over, and you hear nothing.
- When you turn an outlet off while a controller on it still runs, the card asks first. FPP writes to its SD card, and cutting the power can damage that. See [below](#shut-down-first).

**Receivers,** also called remotes, are the boards at the other end of a cable from a controller, often with a power supply of their own. The integration finds them in FPP's string setup, and lists them below their controller with the props that are on them. Most receivers only listen, so FPP cannot tell whether they have power ([some answer](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers#receivers)). Their outlet can:

- The preshow check tells when the outlet of a receiver is off, and during a show you get a message.
- Receivers of a Falcon V4, Falcon V5 or Genius that you [added to the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers) are listed below it in the same way.
- Each receiver of a controller with FPP is a binary sensor, such as *Receiver 33-36*, that is on when its outlet is on. Its attributes have the ports and props. Without an outlet, it is unknown.

**Effects,** such as a snow machine or moving heads, are listed here as well, once you [set them up](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects). The check and the messages work in the same way, except for a device that you set to **Off**: it needs no power.

An outlet that is not available says nothing about what is on it. A controller is then not reachable, as without an outlet.

#### Other things on an outlet

An FM transmitter or static light strings are connected to no controller, but they belong to the show. Select **Add something else** below the controllers, give it a name, and choose its outlet. The name is then on the button of that outlet, next to the controllers on it, and in the question before the outlet goes off.

**The show needs it** is on at first. Then the preshow check tells when its outlet is off, and so does a message during a show. Turn it off for things that may be dark while the show plays.

Several things can have the same outlet. Select the outlet next to a name to change or remove it.

#### Shut down first

**Shut down, then turn off** does it properly, for all controllers on that outlet:

1. If the player is one of them, it stops what plays.
2. FPP shuts down on each controller. The integration waits until none of them answers any more.
3. It waits another 30 seconds, because FPP's web server stops before the rest does. Then the outlet goes off.

This usually takes about a minute, and goes on when you close the card. If a controller still answers after three minutes, the outlet stays on, and the card tells which one it is.

**Turn off anyway** cuts the power at once.

### Outlets and switches

All others, such as the lights of your house.

#### WLED

WLED boards that are part of the show belong in the Controllers block. See [WLED boards](https://github.com/pdobrien/FalconPlayer-HA/wiki/WLED). Others are lights like any other: add them here as switches.

### Automations

The ones you choose. Turn them on or off, and see when they last ran. **Run now** also works while one is disabled, and skips its conditions. During a show it asks again. Turning one off does not stop it when it is already running.

Those that run at a fixed time around the show move with it when you [change its start or end](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-and-end-of-a-show#which-automations-move). So only choose automations that belong to your show.

## Sensors

What else you like to see next to your show: people and cars that your cameras detect, someone where nobody should be, a weather station, the door of the shed. Choose them under **Sensors** in the settings of the card, in the order you like. The block appears with the first one.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/sensors.png" alt="A person detected in the yard, an open shed door, and the values of a weather station" width="390">

- **Detections,** such as those of Frigate, UniFi Protect or Reolink, light up while someone is there. After that, you see when it last happened. That comes from the history of Home Assistant, the last 24 hours, so a restart does not change it.
- **Values,** such as temperature, wind gusts or rain, with their unit.
- **Dangers** are red and also in **Current status**: smoke, gas, carbon monoxide, water, tampering, the kinds *Safety* and *Problem*, and detections with *trespasser*, *intruder* or *glass* in their name.
- **Events,** such as a doorbell, with what happened and when.

Select one for its graph and history. While the block is closed, its title tells what is active, or else the first two values.

| On the card | What it means |
| --- | --- |
| Detected at 5:51 PM | Someone is there since then |
| Clear, last at 5:51 PM | Nobody is there now, and the last one left then |
| Clear | Nobody was there in the last 24 hours, or Home Assistant keeps no history of this sensor |
| Open since 5:51 PM, Closed since 5:51 PM | Doors, windows and other sensors that stay as they are |
| Not available | Home Assistant gets nothing from it. Look at the camera or its integration |
| Not found | The entity is gone or has another name. Choose it again in the settings of the card |

**How it knows.** The kind of a sensor (its device class in Home Assistant) decides what it says and whether it is a danger. The person and vehicle sensors of many cameras have no kind, and Home Assistant only calls them *On* and *Off*. The card recognizes those by words in their name, such as *detected*, *person*, *vehicle* or *trespasser*. If yours has none of them, give it such a name, or choose under **Show as** in its settings that it detects motion or occupancy.

The names are those of Home Assistant. If one is too long, change it there. The block only shows: it sends no messages and changes nothing. A snow or fog machine can [wait until someone is there](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects#only-while-someone-is-there). For everything else, use an automation.

## Cameras

As many cameras and image entities as you like. The pictures are new every 10 seconds, or every 3 seconds while lights are on. Select one for the live view. With an odd number, the first one is large.

## Controllers

Each controller with its highest temperature, lowest voltage, total current and Wi-Fi signal. A weak signal, -70 dBm or lower, is a problem. **Open FPP** opens its own page in a new tab.

Open a controller for:

- its problems, with a restart button when FPP needs one, and a button that resets the fuses that tripped
- [newer versions](#newer-versions) of FPP and its plugins
- its processor, memory and storage use
- its own brightness and volume, when several controllers have one and they are not the same for all
- its ports, with the props that are plugged in there. On boards that measure it, you also see the current of each port, with a switch for its power, and on others the number of pixels. Tap a current to see it over time. Switching a port with a tripped fuse on resets that fuse

While lights are running, switching a port off takes a second tap, so that you do not do it by accident.

FPP turns the ports on when the lights start and off when they stop, so a port you switch off here comes back with the next show.

### Newer versions

When there is a newer FPP, fixes for the version you have, or a newer version of one of its plugins, the controller says **update available**. Open it for what is new and a link to the page of FPP where you install it.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/updates.png" alt="A controller for which FPP 10.6 and a newer Remote Falcon plugin are available" width="390">

- **Nothing is installed from here,** and it is no problem for the show. It can wait until the season is over, and never update right before a show. Keep the player and its remotes on the same version of FPP.
- **Skip** hides one version. For a plugin, that lasts until you install it, because plugins have no version numbers. To take it back, open its update entity in Home Assistant, and choose to clear the skipped version.
- They are also in Home Assistant under **Settings**, with the other updates, as ones that Home Assistant cannot install.
- If you chose a phone for [messages](https://github.com/pdobrien/FalconPlayer-HA/wiki/Messages-on-your-phone), the message of the automatic check before the show mentions them, once for each version. Turn that off under **Preshow check**.

FPP looks for these itself, so it needs the internet. Home Assistant asks it every few hours, but not while something plays, nor in the half hour before a show. Controllers that only have power for the show are asked when it is over. So it can take a day until you hear about something new.

With FPP 9, Home Assistant has FPP look once a day, and shows no release notes for plugins.

**Playing, out of reach:** often only the Wi-Fi of a controller is gone, and it goes on playing, because FPP does not need Home Assistant for that. If another controller can still reach it, for example over a cable between them, the card tells that it still plays, which song, and what FPP warns about. Until it is back, you cannot control it. [How it knows](https://github.com/pdobrien/FalconPlayer-HA/wiki/How-it-works#when-a-controller-does-not-answer)

A fuse trips because a port draws too much, often because of water or a damaged wire. Look at the props on that port before you reset it. If the cause is still there, it trips again.

When you know that a warning of FPP is harmless, choose **Ignore** next to it. It no longer counts as a problem on that controller, also when the measured values in it change. To take that back, choose **Stop ignoring**, or use the [options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#power-updates-mqtt-and-lights) of that controller.

### Settings of a controller

Open a controller and then **Settings**, for what you set once:

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/settings.png" alt="The settings of a player" width="352">

- where the titles and artists of songs come from, only for the player
- how often to ask the controller for its status
- instant updates with [MQTT](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation#instant-updates-with-mqtt-optional), and the topic if it is not found by itself
- whether to add a [light for each model](https://github.com/pdobrien/FalconPlayer-HA/wiki/Models-as-lights)

What each of them does is under [Options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options). When you save, the integration connects to the controller again, which takes a few seconds and does not touch the show. Only an administrator sees this.

![An opened controller with its ports, a light test, and the form of a command](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/sections.png)

## Plugins

Remote Falcon, PulseMesh and Tailscale, if they are installed. Open Remote Falcon to see what waits and what visitors choose most, allow or stop requests, clear them, restart the listener, or choose which [messages](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#messages) you get. See [Remote Falcon and other plugins](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins).

## Display testing

Has arrows that walk along the ports and models, which is handy outside with a phone. See [Testing lights](https://github.com/pdobrien/FalconPlayer-HA/wiki/Testing-lights).

## Run command

All commands of a controller, also those of its plugins, with a form for each. It shows what FPP answers. The only exceptions are commands made of other commands, such as *If*.

## Show history

Every show with its songs, how often each one played, what went wrong, and what played most this season. See [Show history](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history).

## Logs

What happened during the show, the newest first: the songs, what visitors asked for, commands, and everything that went wrong. Choose one source, or only the problems. See [Logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs).

## Help

Links to the [questions and answers](https://github.com/pdobrien/FalconPlayer-HA/wiki/FAQ), to suggest a feature and to ask a question. Administrators can also report a problem here: tell what went wrong, and the card makes a file with your versions, the state of your controllers and the logs, and opens GitHub with the rest filled in. Nothing is sent by itself. See [what is in the file](https://github.com/pdobrien/FalconPlayer-HA/wiki/FAQ#help-and-ideas).

## More than one card

You can have as many cards as you like, on the same dashboard or on different ones, each with its own blocks. For example a small one with only the status, and one with everything. They all show the same, and what you do or set on one appears on the others, also on other devices. If you are changing the settings of the preshow check or of a controller while someone saves them elsewhere, only what you changed yourself stays, and the rest is brought up to date.

Each card remembers in your browser which of its blocks are open. Two cards that are exactly the same on the same page share that.

What you choose in the settings of a card is only for that card: its blocks, outlets and switches, automations, sensors, cameras and weather. When you skip a show, or change its start or end, only the automations of the card that you use move with it. So give those cards the same automations.

## Width

The blocks fill up to four columns when the card has the room. In a dashboard with sections, edit the section and make it wider: a card in a section of two columns gets two columns itself. On a phone, everything stays below each other.

## Settings

In the card's settings, choose the switches, automations, sensors and cameras, and drag the blocks into the order you like or take some out. You can also add the card more than once, each with other blocks, to put them anywhere on your dashboard. With a weather entity, **Weather alerts** tells the weather, and with hourly forecasts also the chance of rain or snow and the wind during the show.

In YAML, everything is optional:

```yaml
type: custom:fpp-card
entity: media_player.fpp  # the player; found by itself when left out
name: Christmas lights
blocks:  # in this order; all of them when left out. New blocks do not appear by themselves in a list of your own
  - show
  - play
  - timing
  - volume
  - brightness
  - check
  - alerts
  - sensors
  - entities
  - cameras
  - controllers
  - plugins
  - test
  - commands
  - history
  - logs
  - help
power:  # the outlets of your controllers, and other switches and lights
  - switch.controllers
  - switch.porch_lights
automations:
  - automation.turn_on_the_power_supplies
sensors:
  - binary_sensor.yard_person_detected
  - sensor.outdoor_temperature
cameras:  # also image entities, or an address such as /local/yard.jpg
  - camera.front_yard
weather: weather.home
queue: true  # up next
playlists: true  # start playlists and sequences
presets: true
```

Version 0.19.0 divided `show` and `play` into more blocks. So a list from before gets the new ones by itself: `check` with `show`, `volume` and `brightness` with `play`, `timing` with either, and `alerts` with `show` if there is a weather entity. Version 0.22.0 added `history`, which joins `logs` in the same way. Version 0.33.0 added `help`, at the end of each list with both `show` and `play`. Version 0.34.0 added `effects`, which comes with `play`. To leave one out, add for example `timing: false`. The settings of the card do that by themselves. The old names `switches`, `automations` and `daylight` still work, for `entities` and `brightness`.
