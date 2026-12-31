Snow machines, fog, bubbles, moving heads and relays: things that your show controls over DMX or with a relay. Here you can keep one off for a while, or run it for some minutes, without changing your sequences.

> **Experimental.** This was tried with real FPP 9.5 and 10.5, by measuring what they send, but not yet with a real snow machine or moving head. [Tell us how it works for you](https://github.com/pdobrien/FalconPlayer-HA/discussions).

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/effects.png" alt="The block with a snow machine that runs for another five minutes, and moving heads that follow the show" width="374">

## Set one up

First, the device has to work in your show, as a model in xLights. Upload your models to FPP with **FPP Connect**. Then, on the dashboard card:

1. Open the **Effects** block, and select **Set up effects**.
2. Give it a name, and choose what it is.
3. Under **Model from xLights**, pick its model. DMX devices come first. If the device hangs on a Falcon or Genius controller, pick it at the FPP that sends to that controller.
4. If it has several channels, enter the one that turns it on. For a moving head, that is its dimmer. Count within the device, as its manual does.
5. For snow and fog, enter the values for the least and the most. They are in the manual too: on many snow machines, everything up to 10 is off, and some only run all the time above 190.
6. Select **Save**, then **Try it for 3 seconds**.

Only an administrator can set up devices. Everyone who may control the player can use them.

## Use it

- **With the show** is the usual way: your sequences decide.
- **Off** keeps it off, also when a sequence turns it on. That stays, also after a restart, until you choose something else. The [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) mentions it. A moving head stays dark, but still moves.
- **Snow for** 30 seconds, 2, 5 or 10 minutes turns it on right away, during a show or without one. The time counts from now, so choosing another one replaces the first: after 2 of 5 minutes, **10 min** means 10 more minutes. **Stop now** ends it. Afterwards, it is off or follows the show, as before.
- **Amount** is how much snow or fog a run makes. What the show does stays as it is in your sequences.

The outlet of a machine has to be on for all of this. You can [add it as well](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power), so that the check tells you when it has no power.

## Safe to leave alone

A machine that does not stop is the last thing you want. So a run always has an end before it begins:

- FPP ends it, not Home Assistant. It ends on time even if Home Assistant restarts or stops.
- Before each run, FPP has to show that it can turn the device off. If that does not work, the device stays off and the card tells you.
- If FPP itself restarts, the run is over.

DMX only goes one way. So nobody can tell whether a machine really runs, or whether it is out of fluid. And if the controller loses its power or its network in the middle of a run, it depends on the machine what it does without a signal.

## Dimming

FPP's brightness plugin dims all channels, not only lights. So dimming, also [by daylight](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness), makes less snow, and it turns moving heads another way. With **Leave it alone when the lights are dimmed**, the plugin leaves these channels out. Of a moving head, only the dimmer still dims. This needs a newer version of the plugin, which comes with FPP 10.

## Automations

Each device has a select with **With the show** and **Off**, and machines for snow and fog have a number for the amount. The action [Run effect](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#run-and-stop-effect) runs one for as long as you like, up to an hour. For example, no snow while it is windy:

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.wind_speed
    above: 15
actions:
  - action: select.select_option
    target:
      entity_id: select.fpp_snow_machine
    data:
      option: "off"
```

## What does not work

- **A device without a model.** Choose **Enter a channel** for it, for example for a relay that is not in xLights. It can be turned off, but not run.
- **Some channels with FPP 9.** It can only run the first third of the channels of a device. For snow machines that is usually enough, because their first channel turns them on. The card tells you if not. Turning off works for all, and FPP 10 runs all.
- **Relays that FPP switches with its command GPIO,** not with a channel. Make a command preset for them.
- Turning the lamp of a moving head on or off, and resetting it.

## How it works

**Off** holds the one channel at 0, with `overlays/range/…`, as with the [props that you turn off](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card). FPP forgets that when it restarts, so Home Assistant tells it again, at the latest after a minute.

**A run** draws the value into the model of the device with FPP's pixel overlays, and leaves its other channels to the show. FPP's own command `Trigger Command Preset In Future` ends it. Each timer has an identifier, and setting it again replaces the one before, so the last choice counts.

For that, each device gets two command presets in FPP: *Home Assistant: Snow machine stops* and, a second later, *Home Assistant: Snow machine follows the show*. The first one sends 0. Without it, FPP would go on with the last value when a sequence does not contain the device. Your own presets stay as they are. If you remove the device from the card, its presets go too.
