## What you need

The `fpp-brightness` plugin on each controller that has to join. In FPP, open **Content Setup > Plugin Manager** and install *Brightness Control Plugin for FPP*. Home Assistant finds it within a minute or so, and adds a *Brightness* number from 0 to 200%.

**DMX fixtures: exclude them first.** The plugin changes every output channel, and it does not know which ones are colors. On a moving head, a channel can also be the pan, the tilt or a mode, and those would change with the brightness. Enter such channels under **Exclude Ranges** on the plugin's page in FPP, or choose the models under **Excluded Models**. Do this on every controller with DMX fixtures or servos. For a device that you add as an [effect](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects#dimming), the card can do it for you.

## All controllers together

With the `fpp-brightness` plugin on a player and at least one of its remotes, the player has one more number: *Brightness of all controllers*. On the card, it takes the place of the player's own brightness.

It shows the level of the brightest controller, and the others keep their difference. If the levels are 100, 60 and 80 and you choose 50, they become 50, 30 and 40. When you go back to 100, they are 100, 60 and 80 again, also after it was at 0.

This is how it works when you have not chosen anything. You can also give all controllers [the same level, or not link them](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#choose-how-the-controllers-go-together).

To make one controller brighter or darker than the others, change its own *Brightness*, which is on its device page and in the opened controller on the card. That is the new difference from then on.

A remote that is off gets its level when it is back. The plugin remembers the levels when a controller restarts.

## Choose how the controllers go together

Open **Brightness** or **Volume** on the card, and choose under **Link the controllers**, or use the [options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#brightness-and-volume-of-all-controllers) of the player. There is one choice for the brightness, and one for the [volume](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#volume):

| Choice | What a slider does | When one controller changes by itself |
| --- | --- | --- |
| **Not linked** | It changes the player only. The others have their own slider in the opened controller on the card | Nothing happens to the others |
| **Together, with their differences** | It changes all of them, in proportion | That is the new difference |
| **The same for all** | It gives all of them the same level | On the player, the others follow. On a remote, it goes back to the level of the others |

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/link.png" alt="The volume on the card, with the choice how to link the controllers" width="390">

Good to know:

- Only controllers with the `fpp-brightness` plugin have a brightness. The others are left out. When fewer than two have it, the card says so in place of this choice.
- With **the same for all**, a change that you make in FPP takes about 15 seconds to reach the others. In Home Assistant, it is at once, also when you use the slider of a remote. A controller that does not keep the level is told three times, and then left alone for a while.
- From **the same for all** to **with their differences**, all begin at the same level. The old differences are gone.
- With **not linked**, the entity *Brightness of all controllers* is removed. Change automations that use it. [Brightness by daylight](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#brightness-by-daylight) still changes all controllers, each in proportion to its own level.

## Volume

FPP has a volume by itself, so this needs no plugin. When only one controller plays sound, such as to an FM transmitter, there is nothing to choose: the slider is that of the player.

With speakers on several controllers, link them as above. The player then also gets the number *Volume of all controllers*. Its media player keeps the volume of the player alone, unless you chose the same for all.

Every controller has a volume in FPP, also one without speakers. With **their differences**, the slider shows the highest one, so set a controller without speakers low.

## Brightness by daylight

Brighter while it is still light outside, and gradually dimmer as it gets dark. Open **Brightness** on the dashboard card, choose what to follow under **Brightness by daylight**, and select **Save**. The same settings are in the [options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#brightness-by-daylight) of the player. It needs the `fpp-brightness` plugin, and works for the player and its remotes together.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/daylight.png" alt="The brightness on the card, while it follows the sun" width="390">

You enter two pairs of numbers: how bright the lights are when it is dark, and in daylight. In between, the brightness changes gradually, and beyond them it stays the same. There are two ways to tell how light it is:

- **The sun.** Home Assistant knows how high the sun is, so you need no sensor. At 0° it sets. At -6°, about half an hour later, it is almost dark. This follows the seasons by itself, but does not know about clouds.
- **A light sensor.** Any sensor outside that shows a number, with your own readings. Every sensor is different, so look at yours when it is as dark as you want for the lower brightness. It also works when a lower number means more light.

| Example | When it is dark | In daylight |
| --- | --- | --- |
| The sun | -6° and 40% | 5° and 100% |
| A sensor that measures lux | 5 lx and 40% | 1000 lx and 100% |

While the block is closed, it shows the brightness, and during a show also what is going on: *by daylight*, *dimming*, *getting brighter* or *daylight paused*. Open it to see why. The bar shows where the light outside is between dark and daylight.

What to know:

- It only works during a show, and from five minutes before one that is scheduled.
- For sensors in lux, each time the light halves, the brightness goes down by about the same amount. Otherwise most of the dimming would happen long before sunset, because daylight has thousands of lux and dusk only a few.
- When the sensor is unavailable, the brightness stays as it is.
- Put the sensor where the show does not shine on it.
- The numbers come on top of the brightness and gamma of your strings in FPP, so 40% can be darker than you expect. See [how it adds up](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#how-it-adds-up-with-the-brightness-in-fpp).

When you move the brightness slider during a show, or an automation does, your brightness stays until the show is over. To go on earlier, turn **Brightness by daylight** on again. The switch is in the same block on the card, and is also there for your automations. When you turn it off yourself, it stays off until you turn it on.

### How fast does it change?

Gradually. There is no moment when the brightness suddenly drops. Every 30 seconds, Home Assistant looks how light it is outside, and where that is between dark and daylight. Halfway between them, the brightness is halfway too. When that is another level than now, all controllers get the new one.

- **By the sun,** it takes as long as the sun does. From 5° above the horizon to 6° below takes about an hour in much of the United States, and an hour and a half or more in northern Europe. From 100% to 70% in an hour is 1% every two minutes, which is too little to see.
- **By a light sensor,** the brightness changes at most 3% every 30 seconds, also when it gets dark quickly. So from 100% to 70% takes at least five minutes.

It only goes to the right level at once when nobody should notice, or when you ask for it:

- five minutes before a scheduled show, while the lights are still off
- when you start a show by hand
- when you save other settings, or turn the switch on again
- five minutes after the show, when it goes back to the brightness for daylight, so that tests are as bright as always

When it is already dark at the start of your show, the brightness is the one for dark all evening, and you do not see it change.

### What about clouds, shadows and headlights?

A light sensor also sees a cloud, a person who stands in front of it, or a car. So one reading does not decide anything. Home Assistant remembers the readings of every 30 seconds, and uses the middle one: half of the readings were lighter, and half were darker. Unlike an average, this does not change at all from a few readings that are very different.

| | Before sunset | After sunset |
| --- | --- | --- |
| Which readings count | The last 5 minutes | The last 5 and the last 15 minutes. It only gets dimmer when both say so |
| A shadow for up to 2 minutes | Nothing happens | Nothing happens |
| A shadow for up to 7 minutes | The lights dim, and get brighter again after it | Nothing happens |
| A longer shadow | The lights dim, and get brighter again after it | The lights dim until a few minutes after the shadow is gone, and stay that way |
| Headlights | Nothing happens, unless they shine on the sensor for minutes | The lights never get brighter |

After sunset, the lights only get dimmer, because light that comes back then is not daylight. From dawn on, it is the other way around. This also means that the brightness follows a few minutes behind the light outside.

Following the sun has none of this, because nothing gets in the way.

## How it adds up with the brightness in FPP

There are two places that set how bright your lights are, and one works on top of the other:

1. **The level in Home Assistant** is that of the `fpp-brightness` plugin. It changes the colors of the show before they go to the ports.
2. **The brightness and gamma of each string** are in FPP's string setup. FPP uses them after that. Home Assistant never changes these.

So **100% in Home Assistant is the brightness that you set in FPP.** With a string at 25% in FPP and gamma 1.0, a level of 50% gives 12.5%.

**Gamma makes dimming stronger.** Because FPP uses the gamma after the plugin, a level of 50% leaves only a quarter of the light with gamma 2.0. This is how much of your usual light is left:

| Level in Home Assistant | Gamma 1.0 | Gamma 2.0 | Gamma 2.2 |
| --- | --- | --- | --- |
| 100% | 100% | 100% | 100% |
| 90% | 90% | 81% | 79% |
| 80% | 80% | 64% | 61% |
| 70% | 70% | 49% | 46% |
| 60% | 60% | 36% | 33% |
| 50% | 50% | 25% | 22% |
| 40% | 40% | 16% | 13% |

Multiply this by the brightness of the string in FPP to know what the pixels do. A string at 25% with gamma 2.0 and a level of 50% gives 25% of 25%, which is about 6%. To the eye, the difference is smaller than these numbers, because people do not see light evenly.

**Low levels make fades less smooth.** A string at 25% in FPP has about 64 steps from dark to its brightest. With gamma 2.0, a level of 50% leaves 16 of them, and 40% only 10. If fades look choppy, use a higher level.

**Levels over 100% do not go past the brightness in FPP.** They make the darker colors brighter, but the brightest ones stay as they are, and colors can look washed out. The lights draw more power on average, but never more than full white does at the brightness you set in FPP. That makes the brightness in FPP the right place for the limit of your fuses and power supplies.

## How it is calculated

For those who want to check the numbers, or tune their own.

**Where the light is** between dark (0) and daylight (1):

- The sun, and sensors without lux: `(now - dark) / (daylight - dark)`
- Lux: the same, with `ln(1 + x)` of each of the three numbers

It is never less than 0 or more than 1. **The level** is then `brightness when dark + that share × (brightness in daylight - brightness when dark)`, rounded to a whole percent.

An example with a lux sensor, 5 lx and 40%, 1000 lx and 100%:

| Reading | Share | Level |
| --- | --- | --- |
| 1000 lx or more | 1 | 100% |
| 300 lx | 0.77 | 86% |
| 100 lx | 0.55 | 73% |
| 30 lx | 0.32 | 59% |
| 10 lx | 0.12 | 47% |
| 5 lx or less | 0 | 40% |

**The light of one pixel** is `string brightness × (level × color / 255) ^ gamma`, with everything from 0 to 1. The plugin does its part in 8 bits: it replaces each color value from 0 to 255 by another one. FPP then does the same for the brightness and gamma of the string. So the steps in between are lost, which is why low levels make fades less smooth.

**Sending it:** the level goes to each controller as FPP's *Brightness* command, and only when it changes. The plugin also has a *Brightness Fade* command, but steps of a few percent are small enough without it.

## Example

This dims the show at 9 PM:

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

## What to avoid

Changing the brightness on the plugin's own page in FPP, or through its web address or MQTT topic, can send the same level to all remotes through MultiSync. Then the differences are gone. Use Home Assistant for this, or the *Brightness* command in FPP, which only changes one controller.
