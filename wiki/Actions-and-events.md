All actions target the media player, so you can address several controllers, an area or a label at once.

## Actions

### Start playlist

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

| Field | What it does |
| --- | --- |
| `playlist` | The name of a playlist, or of a sequence. Needed |
| `repeat` | Repeat until stopped. Off when left out |
| `start_item` | The item to start with. The first is 1 |
| `if_not_running` | Do nothing when this playlist is already playing |
| `schedule_protected` | Keep FPP's scheduler from replacing it |

### Stop playlist

```yaml
# End the show nicely: now, after_item or after_loop
action: fpp.stop_playlist
target:
  entity_id: media_player.fpp
data:
  when: after_item
```

### Extend show

```yaml
action: fpp.extend_show
target:
  entity_id: media_player.fpp
data:
  minutes: 30
```

Up to 120 minutes. When you do this again, it adds up. See [Start and end of a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-and-end-of-a-show) for what moves with it, and the limits.

### Skip next show

```yaml
action: fpp.skip_next_show
target:
  entity_id: media_player.fpp
data:
  automations:
    - automation.outlets_on
```

With `skip: false`, a skipped show plays after all. See [Skip a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Skip-a-show) for what is left out.

### End show early

```yaml
action: fpp.end_show_early
target:
  entity_id: media_player.fpp
data:
  time: "21:15:00"
```

Leave out `time` to end it now. See [Start and end of a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-and-end-of-a-show) for what moves with it, and the limits.

### Play PSA

```yaml
action: fpp.play_psa
target:
  entity_id: media_player.fpp
data:
  name: Tune to 88.1 FM
  when: after_song
```

`name` is the name of a PSA on the card, or of any sequence or playlist in FPP. With `when: now`, it interrupts the song, and FPP goes on with it afterwards. See [PSAs](https://github.com/pdobrien/FalconPlayer-HA/wiki/PSAs).

### Play and stop announcement

```yaml
action: fpp.play_announcement
target:
  entity_id: media_player.fpp
data:
  name: Please keep the driveway clear
```

Plays a recording over the music, which gets quieter for that time. This needs the FPP plugin Announcement Assistant. `name` is the label in the plugin, or its number from 1 to 6. The action fails if another one still plays, or if FPP does not play it. `fpp.stop_announcement` stops it, with FPP 10. See [PSAs](https://github.com/pdobrien/FalconPlayer-HA/wiki/PSAs#over-the-music).

### Run and stop effect

```yaml
action: fpp.run_effect
target:
  entity_id: media_player.fpp
data:
  name: Snow machine
  duration: "00:02:00"
  amount: 60
```

Runs a device from the [Effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects) block for some time from now, at most an hour. If it runs already, this replaces its end. Without `amount`, it takes the one from the card. `fpp.stop_effect` with the same `name` ends it at once. To keep a device off, use its select entity.

### Test lights

```yaml
action: fpp.test_lights
target:
  entity_id: media_player.fpp
data:
  ports: 1, 2, 45B
  pattern: white
  duration: "00:05:00"
```

| Field | What it does |
| --- | --- |
| `ports` | Port numbers with commas in between, such as `1, 2, 45B` |
| `models` | A list with names of models, exactly as in FPP |
| `pattern` | `rgb_chase` (when left out), `rgb_white_chase`, `rgb_cycle`, `rgb_white_cycle`, `white`, `red`, `green` or `blue` |
| `color` | A solid color of your own instead of the pattern, such as `[255, 120, 0]` |
| `brightness` | 1 to 100 percent, on top of the brightness set for each string in FPP |
| `speed` | The time between steps of a chase or cycle, in milliseconds. 1000 when left out |
| `duration` | Stop after this time. A restart of Home Assistant cancels this, and the test goes on |

Leave out `ports` and `models` to test everything. `fpp.stop_test` ends a test.

### Run command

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

This is `POST /api/command` of FPP. When FPP refuses the command, the action fails with FPP's own answer, so your automation stops there. A command runs on the controllers you target, and not on the remotes that follow them. Add those to the target when they need it too.

`fpp.get_commands` answers like this, which is also handy to find the names of arguments:

```yaml
action: fpp.get_commands
target:
  entity_id: media_player.fpp
response_variable: commands
```

## Events

`fpp_show_check` comes with each result of the [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) that is worth a message:

| Data | What it is |
| --- | --- |
| `ready` | `true` or `false` |
| `problems`, `notes` | Lists of texts |
| `show`, `start` | The name of the show, and when it starts. Empty when nothing is scheduled |
| `name`, `device_id` | The player |

`fpp_show_problem` comes when something goes wrong during a show, and when that is solved. Short interruptions are left out:

| Data | What it is |
| --- | --- |
| `solved` | `true` when the problems in this event are over |
| `problems` | A list of texts |
| `name`, `device_id` | The player |

`fpp_weather_alert` comes with each [weather alert](https://github.com/pdobrien/FalconPlayer-HA/wiki/Weather-alerts):

| Data | What it is |
| --- | --- |
| `alerts` | A list. Each has its `kind` (`rain`, `snow` or `wind`), `start`, `end`, `chance`, `wind_speed`, `wind_gust_speed` and `during_show` |
| `messages` | The same in words |
| `name`, `device_id` | The player |

The event entity **Song request** has the type `requested` when a visitor asks, which needs a [Remote Falcon API token](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#add-an-api-token), and `queued` when the song is about to play. Its attributes have the `title`, `artist` and `sequence`.

## Examples

### Tell me when a fuse trips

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

### Stop the show when it gets windy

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

### Turn the house lights off when the show starts

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.fpp_playing
    to: "on"
actions:
  - action: light.turn_off
    target:
      entity_id: light.outside
```

### Do something when a problem lasts

```yaml
triggers:
  - trigger: event
    event_type: fpp_show_problem
    event_data:
      solved: false
actions:
  - action: persistent_notification.create
    data:
      title: Light show problem
      message: "{{ trigger.event.data.problems | join('\n') }}"
```

[Brightness](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness) has an example that dims the show, and [Check pixels](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-pixels) one that counts your pixels every morning.
