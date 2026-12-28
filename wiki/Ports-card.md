A second card, **Falcon Player ports**, shows what is plugged in where: every controller, its ports, and the props on each port in the order FPP has them, with the number of pixels of each prop, port and controller. It is also made for setting up and finding faults, on your phone next to the controller.

![Three controllers with their ports, receivers and props, while one port is tested](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/ports.png)

- **Test** any prop, port, receiver or whole controller with the light bulb next to it. A bar at the bottom has the pattern and brightness, which you can change during the test, and arrows that go to the next prop or port. One test runs at a time. During a show, the card asks again first.
- **Turn off** a port or prop with the power button, for example when a prop is damaged. It stays dark during the show, while everything else on the port plays on, until you turn it on again. A test still lights it. During a show, the card asks you to press again.
- **Current** is shown for each port, receiver and controller, on boards that measure it. During a test it is read every 2 seconds. When a fuse trips, the power button of that port resets it.
- **Check pixels** counts the pixels that respond, on boards that measure current, and tells in which prop a port breaks. See [Check pixels](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-pixels).
- **Find a prop or port** shows only what fits, for example `arch` or `port 45`.
- Ports on receivers, also called remotes, are grouped by receiver. When several smart receivers share a cable, each has its own letter, as in FPP: port 45B is the first port of receiver B on the cable of ports 45 to 48.
- A large prop with several strings, which xLights names *Tree-str-1*, *Tree-str-2* and so on, counts as one prop. Its first string tells how many pixels it has in all.
- Controllers that are off are there too, as they were the last time. A new controller has to be on once.

The names and pixels come from the string setup in FPP, which xLights fills in when you upload the outputs. LED panels, DMX and other outputs are not shown.

The card uses all the width it gets, with one column on a phone and more on a wide screen. When there is room for more columns than you have controllers, the longest ones get several. In a dashboard with sections, edit the section and make it wider.

## Turning things off

- Home Assistant remembers it and tells FPP again when a controller restarts. This can take a minute after a controller starts.
- The check before the show mentions what is off.
- A dark prop still has power. On boards with electronic fuses, turning off a whole port also cuts its power, but FPP turns that on again when the lights start. The port then stays dark. So unplug the power supply before you work on the wiring.
- While something is off, FPP keeps sending data, also when nothing plays.

## How it works

**Where the names come from.** FPP keeps a list of strings for each port, with a name, a first channel and a number of pixels for each. That is what this card reads. Null pixels are not counted as pixels of a prop.

**Turning off** does not change that setup. FPP can hold a range of channels at a fixed value with its pixel overlays, and the integration tells it to hold the channels of the prop at 0. That goes over the sequence and models, but a light test goes over it again, so you can still test the prop. See [What happens to a frame](https://github.com/pdobrien/FalconPlayer-HA/wiki/How-it-works#what-happens-to-a-frame). The first channels are remembered with the name of the prop, so when you upload a new setup from xLights, the prop stays off at its new place, as long as it has the same name on the same port.

**Props that share channels** go dark together, because they get the same data.

**Fuses.** On boards with electronic fuses, FPP switches the power of a port with `Set Port Status`. A tripped fuse is reset in the same way.

## Settings

In YAML, everything is optional:

```yaml
type: custom:fpp-ports-card
name: Ports and props
controllers:  # device IDs, easier to pick in the card's settings; all of them when left out
  - 0123456789abcdef0123456789abcdef
controls: true  # the buttons to test and turn off
```
