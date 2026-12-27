Each controller has its own options. Go to **Settings > Devices & services > Falcon Player** and select the gear next to a controller. A player has all of these subjects. A controller in remote mode only has *Updates, MQTT and lights*.

## Show check and messages

| Option | Default | What it does |
| --- | --- | --- |
| Check before the show | 30 minutes | How long before a scheduled show to [check](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) that everything is ready, up to 240 minutes. Your controllers need power by then. 0 turns the check off |
| Send messages to | nobody | The phones that get [messages](https://github.com/pdobrien/FalconPlayer-HA/wiki/Messages-on-your-phone), or anything else that Home Assistant can send messages to |
| Everything is ready for the show | on | One message when the check finds no problem |
| Something is wrong before the show | on | What the check found |
| Problems during the show, and when they are solved | on | Such as a tripped fuse or a controller that drops out |
| Song requests | on | Only with Remote Falcon on the player |
| Least time between messages about requests | 10 minutes | Requests in between are left out. 0 tells about every one |

## After the show

| Option | Default | What it does |
| --- | --- | --- |
| Automations that run later, too | none | The automations that have to wait when you [extend a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Extend-the-show). They need a trigger with a fixed time |

## Remote Falcon

Only when the plugin is on the player.

| Option | What it does |
| --- | --- |
| Remote Falcon API access token, API secret key | Shows requests as soon as visitors make them. See [how to get them](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#add-an-api-token) |

## Updates, MQTT and lights

| Option | Default | What it does |
| --- | --- | --- |
| Update interval | 10 seconds | How often to ask the controller for its status, from 2 to 300 seconds. [Out of step](https://github.com/pdobrien/FalconPlayer-HA/wiki/Entities#playing) needs 30 seconds or less |
| Use MQTT for instant updates | on | Does nothing until FPP [uses the same broker](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation#instant-updates-with-mqtt-optional) |
| MQTT topic | found by itself | Only needed when it is not found. It looks like `falcon/player/FPP` |
| Add a light for each model | off | See [Models as lights](https://github.com/pdobrien/FalconPlayer-HA/wiki/Models-as-lights). This can add many lights |
| Ignored warnings | none | Warnings of FPP that do not count as a problem. Only there when FPP has a warning, or when you ignored one before. The [Dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card) has the same choice next to each warning |
