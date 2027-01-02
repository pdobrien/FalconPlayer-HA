Snow machines, fog, bubbles, moving heads and relays: things that your show controls over DMX or with a relay. Here you can keep one off for a while, or run it for some minutes, without changing your sequences.

> **Experimental.** This was tried with real FPP 9.5 and 10.5, by measuring what they send. Not tried yet: a real snow machine or moving head, a device on a Falcon or Genius controller, and leaving devices out of the dimming with the real brightness plugin. [Tell us how it works for you](https://github.com/pdobrien/FalconPlayer-HA/discussions).

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/effects.png" alt="The block with a snow machine that runs for another three minutes, and a fog machine and moving heads that follow the show" width="374">

## Set one up

Each device takes a minute, once, and everything happens on the dashboard card.

| By itself | What you tell |
| --- | --- |
| Which of your models sound like such a device, by their names | Whether that is right. All others, you pick yourself |
| Where its channels are, and how many it has | Which channel turns it on, if it has several |
| The way that FPP ends a run | For snow and fog: the values for the least and the most |

### Found in your models

FPP does not know which of your models are snow machines or moving heads. It only has their names and channels. So the card goes by what people call them: a model such as *Snow_Machine*, *Fogger*, *Bubbler* or *Moving Head 1* appears at the top of the **Effects** block.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/effects-found.png" alt="A snow machine and two moving heads, found in the models" width="374">

- **Set up** opens the form with its name, its kind and its model filled in. Check the values, and save. For a moving head, you also enter the channel of its dimmer. If you set up one before with as many channels, its values are filled in as well.
- **No** if it is something else. The card does not ask about it again, and you can still set it up yourself.

| Kind | Names that it knows, in one word or more, also with a number or a place |
| --- | --- |
| Snow machine | Snow machine, maker, blower, gun, cannon, jet, storm, master, generator or FX, flurry machine. Also *Snow*, *Flurries* and *Blizzard* alone |
| Fog or haze machine | Fogger, hazer, fazer, fog, haze or smoke machine, fog generator, fog jet, ground fog, low fog, dry ice. Also *Fog*, *Haze*, *Smoke*, *Mist* and *Geyser* alone |
| Bubble machine | Bubbler, bubble machine, maker, blower, generator. Also *Bubbles* alone |
| Moving head | Moving head, light, spot, beam or wash, mover, MH, Sharpy, and *Spot*, *Beam* and *Wash* with at least 8 channels |

It also knows some German, Dutch and French names. Props with such a word in their name, such as *Snowman*, *Snowflake*, *Smoke stack* or *Bubble lights*, are left alone, and so is everything with more than 64 channels. If yours has another name, set it up yourself as below.

### Before you begin

- The device works in your show: it is connected, its DMX address is set, and if you use xLights, it is a model there, such as **DMX General** or a moving head.
- Your models are in FPP. In xLights, open **Tools > FPP Connect**, and choose to upload the **Models** too. Or [add them by hand](#without-xlights). If FPP asks for a restart afterwards, do that when no show is running.
- The controller is on, and in Home Assistant.
- You have the manual of the device at hand, for its channels and values.

### On the card

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/effects-setup.png" alt="The form for a new snow machine, with its name, kind, model and values" width="374">

1. Open the **Effects** block, and select **Set up effects**, or **Set up** next to one that was found.
2. Give it a name, and choose what it is.
3. Under **Model from FPP**, pick its model. DMX devices come first. Spaces in the name are underscores in FPP.
   - A device on the DMX port or a USB dongle of an FPP: pick it at that FPP.
   - A device on a Falcon or Genius controller: pick it at the FPP that sends to that controller.
4. If it has several channels, enter the one that turns it on. For a moving head, that is its dimmer. Count within the device, as its manual does.
5. For snow and fog, enter the values for the least and the most. On many snow machines, everything up to 10 is off, and some only run all the time above 190.
6. Select **Save**, then **Try it for 3 seconds**. If nothing happens, see [below](#it-does-not-react).

To change or remove one later, open **Set up effects** again and choose it under **Device**.

Only an administrator can set up devices. Everyone who may control the player can use them.

A model that you uploaded a moment ago can take a minute to appear. If you rename a model or change its channels in xLights, upload your models again. When FPP no longer has the model, the card says so, and you pick it again.

### Without xLights

You can add a model in FPP yourself, for example if you make your sequences with another program:

1. In FPP, open **Input/Output Setup > Pixel Overlay**, and select **Add**, then **Channel**.
2. Give it a name, such as *Snow_machine*. Enter the first channel of the device in FPP as its start channel, and the number of channels that it has.
3. Set **Ch./Node** to 1.
4. Save, and restart FPP if it asks for that, when no show is running.

After a minute, the card lists it under **Model from FPP**.

### It does not react

- Does it react in your show, or with a [light test](https://github.com/pdobrien/FalconPlayer-HA/wiki/Testing-lights) of that model? If not, look at its cable, its DMX address and the output in FPP first.
- Is it the right channel? Some machines have one channel for the pump and another one for the fan.
- Is the value high enough? Enter 255 for the most, and try 100% again.
- Did you pick it at the right FPP? A remote plays by itself, so a device that hangs on a remote has to be set up there.
- With FPP 9, the card may say that this version cannot turn on the channel. See [what does not work](#what-does-not-work).

## Use it

- **With the show** is the usual way: your sequences decide.
- **Off** keeps it off, also when a sequence turns it on. That stays, also after a restart, until you choose something else. The [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) mentions it. A moving head stays dark, but still moves. You can also choose this while the controller is off. Then it counts from the moment when the controller is there.
- **Snow for** 30 seconds, 2, 5 or 10 minutes turns it on right away, during a show or without one. **Stop now** ends it. Afterwards, it is off or follows the show, as before.
- **Amount** is how much snow or fog a run makes. What the show does stays as it is in your sequences.

### Only while someone is there

Fog for nobody is a waste of fluid. If your cameras detect people or cars, a device can wait for them. Open **Set up effects**, choose the device, and turn on **Only while someone is there**:

- **Sensors:** the detections that count, for example those of Frigate, UniFi Protect or Reolink. One of them is enough. Any binary sensor or toggle helper works, also one for a gate or a button.
- **How long after the last one?** Detections are often short, and people stand still. So the device goes on for some minutes after the last one, 5 at first. A new detection starts that time again.

Your sequences still decide when there is snow or fog. While nobody is there, the device is kept off, and the card says *Off until someone is there*, with the time of the last visitor.

- **Off** goes over this: then it stays off, whoever comes.
- You can still run it by hand while nobody is there. Afterwards, it waits again.
- When none of its sensors has been available for five minutes, the device follows the show as if it had none, because a broken camera must not spoil your show. The card says so, and so does the preshow check.
- Home Assistant does the waiting. If it is gone while nobody is there, the device stays off until Home Assistant is back, or FPP restarts.

To also see the detections themselves, choose them under [Sensors](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#sensors) on the card.

### Its outlet

If a smart plug powers the device, tell which one. As soon as you save a device, it is listed under **Outlet assignments** in **Home Assistant entities**, together with your [controllers and receivers](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power). Choose its outlet, or **Permanently powered**. Without a smart plug, you can leave it at *Not known*. While its outlet is off:

- The device on the card tells that it has no power, and you cannot run it. The action `fpp.run_effect` fails and names the outlet.
- The preshow check tells it, and so does a message during a show. If you set the device to **Off**, it needs no power, and nobody tells you.

The integration never turns the outlet on or off for a device. Your automations do that, as for the controllers. Changing the device later keeps its outlet.

### When you change your mind

The last choice always counts, also when it comes from another card, another phone or an automation:

| While it runs | What happens |
| --- | --- |
| Another time, longer or shorter | It counts from now, and replaces the end from before. After 2 of 5 minutes, **10 min** means 10 more minutes |
| Another amount | At once, and the end stays the same |
| **Stop now** | It stops, and is off or follows the show, as before |
| **Off** | It is off at once, and does not come back later |
| **With the show** | The run ends, and your sequences decide again |
| A run while it is set to **Off**, or waits for someone | It runs, and then it is off or waits again |

## Safe to leave alone

A machine that does not stop is the last thing you want. So a run always has an end before it begins:

- FPP ends it, not Home Assistant. It ends on time even if Home Assistant restarts or stops.
- Before each run, FPP has to show that it can turn the device off. If that does not work, the device stays off and the card tells you. This matters above all with FPP 9, which can miss command presets that are saved shortly after each other.
- If FPP itself restarts, the run is over.

There is one exception: if you run a device that is set to **Off** or waits for someone, Home Assistant is the one that keeps it off afterwards. If it is gone by then, the device follows the show until Home Assistant is back.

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

For those who want to know. The [order in which FPP builds a frame](https://github.com/pdobrien/FalconPlayer-HA/wiki/How-it-works#what-happens-to-a-frame) helps: a sequence comes first, then overlays, and then channels that are held at one value.

### Off

**Off** holds the one channel that turns the device on at 0, with `overlays/range/…`, as with the [props that you turn off](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card). That goes over the sequence and over a run. The other channels go on with the show, which is why a moving head still moves.

FPP forgets this when it restarts. So Home Assistant tells it again every minute, and right after a restart. A restart can be over within three seconds, so Home Assistant also looks at how long FPP says that it has been running.

### A run

A run draws the value into the model of the device with FPP's pixel overlays, and leaves its other channels to the show. FPP's own command `Trigger Command Preset In Future` ends it. Each timer has an identifier, and setting it again replaces the one before, so the last choice counts.

For that, each device gets two command presets in FPP: *Home Assistant: Snow machine stops* and, a second later, *Home Assistant: Snow machine follows the show*. The first one sends 0. Without it, FPP would go on with the last value when a sequence does not contain the device. Your own presets stay as they are. If you remove the device from the card, its presets go too.

The order of a run:

1. Home Assistant looks whether both presets are there, and saves them if not.
2. It triggers both once, and looks whether the model goes on and off. If not, there is no run.
3. It sets both timers.
4. Only then it turns the device on, and reads back whether FPP took the value. If a device was off, that is taken back now.
5. FPP ends the run. If the device was off or waits for someone, Home Assistant holds it at 0 again.

### Waiting for someone

While nobody is there, the device is held at 0, in the same way as with **Off**.

| What happens | What the device does |
| --- | --- |
| A sensor goes on | It follows the show at once |
| The last sensor goes off | It goes on for the time that you chose, and then it is held at 0 |
| Another detection within that time | The time starts again when that one is over |
| All sensors are unavailable | Nothing changes for five minutes, for example while Home Assistant starts and your cameras are not there yet. After that, it follows the show |
| Some sensors are unavailable | The others decide |
| You run it by hand | It runs, whoever is there. Afterwards, the sensors decide again |
| The connection to FPP is lost at that moment | FPP is told within a minute after it is back |

We measured what leaves FPP, with a wait of one minute: on and off again within 0.2 seconds of a sensor, and off 60 seconds after the last visitor. How fast your camera notices someone comes on top of that.

### What is kept

The devices with their sensors and outlets are in the options of the controller that sends their channels. What you chose last (off, the amount, the end of a run) and when someone was there last is in Home Assistant's storage, in `fpp.effects`. So all of it stays after a restart, and is part of your backup.
