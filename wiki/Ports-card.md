A second card, **Falcon Player ports**, is best on [a tab of its own](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation#3-add-the-ports-tab). It shows what is plugged in where: every controller, its ports, and the props on each port in the order FPP has them, with the number of pixels of each prop, port and controller. It is also made for setting up and finding faults, on your phone next to the controller.

![Three controllers with their ports, receivers and props, while one port is tested](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/ports.png)

- **Test** any prop, port, receiver or whole controller with the light bulb next to it. A bar at the bottom has the pattern and brightness, which you can change during the test, and arrows that go to the next prop or port. One test runs at a time. During a show, the card asks again first.
- **Turn off** a port or prop with the power button, for example when a prop is damaged. It stays dark during the show, while everything else on the port plays on, until you turn it on again. A test still lights it. During a show, the card asks you to press again.
- **Current** is shown for each port, receiver and controller, on boards that measure it. During a test it is read every 2 seconds. Tap a current to see it over time, for as long as Home Assistant keeps its history. When a fuse trips, the power button of that port resets it.
- **Draws less than usual** appears below a port when part of a prop is probably dark. See [below](#a-port-that-draws-less-than-usual).
- **No power** appears next to a receiver when its outlet is off, if you [chose the outlet](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power) of that receiver on the other card. FPP itself cannot tell, because receivers only listen.
- **Check pixels** counts the pixels that respond, on boards that measure current, and tells in which prop a port breaks. See [Check pixels](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-pixels).
- **Up to** tells how much a port could draw with everything white. See [below](#what-a-port-could-draw).
- **Groups from xLights** are at the end of the card. Test all props of a group at once, such as all arches, whichever controllers they are on. This needs FPP 10.6 or later on at least one controller, and xLights 2026.18 or later: when you upload with FPP Connect, set **Models** to *All* or *Local*.
- **The setup changed** appears on a controller after you upload another one from xLights. It lists which props belong on another port now, are new or gone, or have another number of pixels. Choose **Done** when the wires are right. It is in the [logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs) as well.
- **Print or save this list** with the printer button: on paper for the box with your controllers, with a square to tick for each port, or as a table (CSV) for Excel and other programs. The apps of Home Assistant cannot print, so open your dashboard in a browser for that.
- **Find a prop or port** shows only what fits, for example `arch` or `port 45`.
- Ports on receivers, also called remotes, are grouped by receiver. When several smart receivers share a cable, each has its own letter, as in FPP: port 45B is the first port of receiver B on the cable of ports 45 to 48.
- A large prop with several strings, which xLights names *Tree-str-1*, *Tree-str-2* and so on, counts as one prop. Its first string tells how many pixels it has in all.
- Controllers that are off are there too, as they were the last time. A new controller has to be on once.
- **Falcon V4, Falcon V5 and Genius** controllers that you [added to the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers) are there as well, with their receivers, and with currents and fuses if they tell them. The integration only reads from these, so they have no buttons to test or turn off anything. This is experimental.

The names and pixels come from the string setup in FPP, which xLights fills in when you upload the outputs. LED panels, DMX and other outputs are not shown.

The card uses all the width it gets, with one column on a phone and more on a wide screen. When there is room for more columns than you have controllers, the longest ones get several. In a dashboard with sections, edit the section and make it wider.

## A port that draws less than usual

When a string breaks in the middle, the rest of it stays dark, but the show goes on, and on a large display you may not see it for days. On boards that measure current, the integration notices that the port draws less than it used to. It then shows how much less on this card, writes it in the [logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs) and the [history](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history), and mentions it in the [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show). It does not send a message by itself.

- Look at the props on that port, or use [Check pixels](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-pixels) to find out where it breaks.
- The hint goes away by itself after a repair, once several songs draw as much as before.
- If you changed something on purpose, for example the brightness of the port or your sequences, choose **This is fine**. The port is then learned again. After changing the props on a port in FPP, that happens by itself. To learn all ports again, for example when the props change after Halloween, choose [Reset season](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history#reset-season) on the other card.

It needs time to learn: each song has to play twice, and then nine more songs, so nothing happens on the first evening or so. It also needs at least four ports that draw something, to tell a broken string from lights that are all dimmed. It only finds a loss of about a third of a port or more. [How it knows](#how-it-works)

## What a port could draw

Next to each port, receiver and controller is an estimate of its current with every pixel at full white, for example *up to 3.4 A*. It helps to choose a power supply, or to decide whether one more prop fits on a port, also on boards that do not measure. What a port really draws is usually much less, because hardly any show turns everything white.

It is the number of pixels, times 50 mA, times the brightness that is set up for the strings in xLights. A light with only one color counts as a third. The [brightness](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness) that you choose on the other card is not in it.

An estimate above 5 A is underlined, because that is more than the fuse of most ports takes. That is no fault: it only means that a white scene at full brightness could blow the fuse. If your pixels or fuses are different, change both numbers in the settings of the card, or turn the estimate off. The data sheet of your pixels has the right number, often as watts: 0.6 W at 12 V is 50 mA.

## Turning things off

- Home Assistant remembers it and tells FPP again when a controller restarts. That usually takes seconds, and at most a minute after a controller starts.
- The check before the show mentions what is off.
- A dark prop still has power. On boards with electronic fuses, turning off a whole port also cuts its power, but FPP turns that on again when the lights start. The port then stays dark. So unplug the power supply before you work on the wiring.
- While something is off, FPP keeps sending data, also when nothing plays.

## How it works

**Where the names come from.** FPP keeps a list of strings for each port, with a name, a first channel and a number of pixels for each. That is what this card reads. Null pixels are not counted as pixels of a prop.

**Turning off** does not change that setup. FPP can hold a range of channels at a fixed value with its pixel overlays, and the integration tells it to hold the channels of the prop at 0. That goes over the sequence and models, but a light test goes over it again, so you can still test the prop. See [What happens to a frame](https://github.com/pdobrien/FalconPlayer-HA/wiki/How-it-works#what-happens-to-a-frame). The first channels are remembered with the name of the prop, so when you upload a new setup from xLights, the prop stays off at its new place, as long as it has the same name on the same port.

**Props that share channels** go dark together, because they get the same data.

**Draws less than usual.** How much a port draws depends on the song, so the average of each song is learned for each port. When a song ends, each port is compared with that average. If all ports draw less, the lights are dimmed, so only the difference with the other ports counts. A single song still says little, because lights blink and the current is only read every 10 seconds. So the middle value of the last nine songs decides: below 70% of the usual, the hint appears, and above 85% it goes away. This was tried on the measurements of three evenings with twelve ports: there was no false alarm, and half a port going dark was found within 10 to 70 minutes. Songs that were cut short, ports where something is turned off, and light tests do not count, and neither does anything when the [update interval](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#power-updates-mqtt-and-lights) is longer than 20 seconds.

**Groups.** FPP tells which channels belong to a group. The integration compares them with the channels of each controller, and starts FPP's light test only on those that send something to the group, and only for that part. That includes what a player sends over the network, for example to a Falcon.

**What changed** is found by comparing the names and pixels on each port with how they were when you last chose **Done**. So several uploads in a row are one list, and if you go back to the old setup, the list goes away.

**Fuses.** On boards with electronic fuses, FPP switches the power of a port with `Set Port Status`. A tripped fuse is reset in the same way.

## Settings

In YAML, everything is optional:

```yaml
type: custom:fpp-ports-card
name: Ports and props
controllers:  # device IDs, easier to pick in the card's settings; all of them when left out
  - 0123456789abcdef0123456789abcdef
controls: true  # the buttons to test and turn off
estimate: true  # what ports could draw with everything white
pixel_ma: 50  # the current of a pixel at full white, in mA
fuse: 5  # ports that could draw more are underlined, in A; 0 for none
```
