> **Experimental:** support for Falcon, Genius, Baldrick and the other controllers and receivers on this page has not been tested on real hardware yet, only with simulated controllers. If you have one, please [tell how it works for you](https://github.com/pdobrien/FalconPlayer-HA/issues).

Your player may send the show to controllers that do not run FPP, such as a Falcon F16V4, a Genius or a Baldrick. Add them, and you see on the card whether they are there and fine, and hear about it when one is not.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/other.png" alt="Four controllers without FPP on the card. One is open, with its temperature, voltage and the current of each port" width="374">

## Add a controller

1. Open **Controllers** on the dashboard card and choose **Add another kind of controller**. It lists what your player found, and is only there when it found something, and only for administrators.
2. Select **Add** next to the ones that your show needs.
3. If one has an outlet, choose it under [Outlet assignments](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power).

If one is missing, look at **Status/Control > MultiSync** in FPP. What is not there cannot be added. The list is read again every five minutes.

WLED boards are not in this list. They have [a page of their own](https://github.com/pdobrien/FalconPlayer-HA/wiki/WLED).

## What each one tells

| Controller | What you see |
| --- | --- |
| Falcon V5 (F16V5, F48V5, F32V5) | Temperatures, voltages, test mode, and the current and fuse of each port, also on its receivers. Blown fuses can be [reset](#reset-blown-fuses-falcon-v5) |
| Falcon V4 (F16V4, F48V4) | Temperatures, voltages and test mode |
| Falcon V3 and older | Voltages |
| Genius | Its ports with their props and pixels, also those on receivers. With firmware 2, also the current of each port, and the test mode. With eFuses, also the fuses |
| Baldrick | Firmware, test mode, frames per second, and since when it is on |
| HinksPix, SanDevices, AlphaPix, ESPixelStick, Twinkly | Only whether it is there |

Each one also becomes a device in Home Assistant, with [entities](https://github.com/pdobrien/FalconPlayer-HA/wiki/Entities#controllers-without-fpp) for all of this.

### Reset blown fuses (Falcon V5)

When a fuse has blown, the opened controller on the card has a button for it. Tap it twice, so that nobody does it by accident. It is also the button **Reset tripped fuses** of the controller in Home Assistant, for your automations.

Find out first why the fuse has blown: a short circuit in a wire or a prop is still there after a reset. If you want a switch for each port of a Falcon V5 as well, look at [Falcon Controller](https://github.com/ShowPilotFPP/ha-falcon-controller) in the Marketplace. You can use both.

### Genius, and its other names

Experience Lights also makes Genius controllers that are sold under other names. They are read the same way: **Mattos Designs Dragon 8**, **Light-O-Rama Aurora Core**, **Your Pixel Store VIVID** and **Minleon PixelLink**.

- **Props and pixels** come from the setup of the controller, as xLights uploads it. Ports without any are left out.
- **Current** needs firmware 2, which is for controllers of 2023 and later. On the PRO controllers, use 2.3.12 or later: the maker fixed their readings in that version. The ports of receivers do not measure.
- **Fuses** can only be seen on PRO controllers with eFuses. The others have fuses that reset themselves, and cannot tell.
- **No power** on several ports at once means that a power input of the controller is dead, not that all those fuses have blown.

If something looks different on the page of your Genius, you can help: download the diagnostics of your player under **Settings > Devices & services > Falcon Player**, and attach them to an [issue](https://github.com/pdobrien/FalconPlayer-HA/issues). They have the names of everything that it tells, and not the values.

## Receivers

Most receivers only listen, so nothing can tell whether they work. Falcon V5 receivers answer:

- **On a Falcon V5 controller,** each receiver is listed with the current and fuse of its ports. When one answered before and stops, that is a problem. One that never answered since Home Assistant started is only mentioned in the check before the show. One that is plugged in but not set up on the controller is left out.
- **On a controller with FPP** and the hardware to hear them, their ports are on the [Ports card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card) with their current. During a show, you hear about a Falcon V5 receiver that has not answered since FPP started. FPP keeps the last answer forever, so it cannot tell when one stops later.

What arrives from a receiver is the current, fuse and number of pixels of each port. A voltage or temperature does not.

## What you hear about

In the [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show), during a show, and later in the [logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs) and the [history](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history):

- It cannot be reached, or its outlet is off.
- It is in its test mode, so it ignores the show.
- It is hotter than its own limit, so it dims its lights.
- A fuse has blown, ports with lights have no power, or a receiver does not answer any more.

## How it works

Home Assistant asks your player, and your player asks the controller, as FPP's own MultiSync page does. So this also works when the controllers are on a network that Home Assistant cannot reach. A controller that does not answer three times in a row is gone.

FPP only passes on the first page of what a Falcon says. For the rest, which is the ports and the temperatures of old firmware, the question goes through the player to the controller itself. If FPP cannot forward it, Home Assistant asks the controller directly, after checking that it has the same name as the one that FPP means.

A Genius is asked for its setup every five minutes, and for its test mode and currents every 30 seconds, in the same way. On a Genius, some addresses change things when they are only opened, such as the power of a port. So the integration has a fixed list of four that only read, and never asks for anything else.

Everything here only reads, with one exception: the button that resets the fuses of a Falcon V5 sends the same command as the button on the page of the controller (`FR`). Nothing else is ever changed on these controllers. The answers of a Falcon and the setup of a Genius also have the password of the Wi-Fi in them. That is never saved or shown.
