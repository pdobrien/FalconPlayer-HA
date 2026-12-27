## All controllers together

With the `fpp-brightness` plugin on a player and at least one of its remotes, the player has one more number: *Brightness of all controllers*. On the card, it takes the place of the player's own brightness.

It shows the level of the brightest controller, and the others keep their difference. If the levels are 100, 60 and 80 and you choose 50, they become 50, 30 and 40. When you go back to 100, they are 100, 60 and 80 again, also after it was at 0.

To make one controller brighter or darker than the others, change its own *Brightness*, which is on its device page and in the opened controller on the card. That is the new difference from then on.

A remote that is off gets its level when it is back. The plugin remembers the levels when a controller restarts.

## Brightness by daylight

Brighter while it is still light outside, and gradually dimmer as it gets dark. Choose this in the [options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#brightness-by-daylight) of the player. It needs the `fpp-brightness` plugin, and works for the player and its remotes together.

You enter two pairs of numbers: how bright the lights are when it is dark, and in daylight. In between, the brightness changes gradually, and beyond them it stays the same. There are two ways to tell how light it is:

- **The sun.** Home Assistant knows how high the sun is, so you need no sensor. At 0° it sets. At -6°, about half an hour later, it is almost dark. This follows the seasons by itself, but does not know about clouds.
- **A light sensor.** Any sensor outside that shows a number, with your own readings. Every sensor is different, so look at yours when it is as dark as you want for the lower brightness. It also works when a lower number means more light.

| Example | When it is dark | In daylight |
| --- | --- | --- |
| The sun | -6° and 40% | 5° and 100% |
| A sensor that measures lux | 5 lx and 40% | 1000 lx and 100% |

What to know:

- It only works during a show, and from five minutes before one that is scheduled. Five minutes after the show, the brightness goes back to the one for daylight, so that tests are as bright as always.
- It changes at most 3% every half a minute, except at the start of a show.
- With a light sensor, the middle one of the readings of the last five minutes counts. So headlights and small clouds make no difference. After sunset, the lights only get dimmer, until dawn. Put the sensor where the show does not shine on it.
- For sensors in lux, each time the light halves, the brightness goes down by about the same amount. Otherwise most of the dimming would happen long before sunset, because daylight has thousands of lux and dusk only a few.
- When the sensor is unavailable, the brightness stays as it is.
- More than 100% also draws more power than usual. Mind your fuses and power supplies.

When you move the brightness slider during a show, or an automation does, your brightness stays until the show is over. To go on earlier, turn **Brightness by daylight** on again. It is under the slider on the card, and also a switch for your automations. When you turn it off yourself, it stays off until you turn it on.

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
