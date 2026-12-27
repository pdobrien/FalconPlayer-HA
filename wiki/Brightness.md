With the `fpp-brightness` plugin on a player and at least one of its remotes, the player has one more number: *Brightness of all controllers*. On the card, it takes the place of the player's own brightness.

It shows the level of the brightest controller, and the others keep their difference. If the levels are 100, 60 and 80 and you choose 50, they become 50, 30 and 40. When you go back to 100, they are 100, 60 and 80 again, also after it was at 0.

To make one controller brighter or darker than the others, change its own *Brightness*, which is on its device page and in the opened controller on the card. That is the new difference from then on.

A remote that is off gets its level when it is back. The plugin remembers the levels when a controller restarts.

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
