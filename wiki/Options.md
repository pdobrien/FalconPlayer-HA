You can change nearly all of these on the [Dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card), right where you use them. Only *After the show* is just here. They are the same settings, so it does not matter where you change them.

Each controller has its own options. Go to **Settings > Devices & services > Falcon Player (FPP) Show Control** and select the gear next to a controller. A player has all of these subjects. A controller in remote mode only has *Power, updates, MQTT and lights*.

## Show check and messages

| Option | Default | What it does |
| --- | --- | --- |
| Check before the show | 30 minutes | How long before a scheduled show to [check](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) that everything is ready, up to 240 minutes. Your controllers need power by then. 0 turns the check off |
| Send messages to | nobody | The phones that get [messages](https://github.com/pdobrien/FalconPlayer-HA/wiki/Messages-on-your-phone), or anything else that Home Assistant can send messages to |
| Everything is ready for the show | on | One message when the check finds no problem |
| Something is wrong before the show | on | What the check found |
| Problems during the show, and when they are solved | on | Such as a tripped fuse or a controller that drops out |
| Mention updates for FPP and its plugins | on | In the message of the check before the show, once for each version. See [Newer versions](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#newer-versions) |

On the card, these are under [Preshow check](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#preshow-check).

## Messages about Remote Falcon

Only with Remote Falcon on the player. On the card, these are under **Plugins**, **Remote Falcon**, [**Messages**](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#messages).

| Option | Default | What it does |
| --- | --- | --- |
| Send messages to | the same as for the show | Until you choose somebody here, or nobody |
| Viewer requests a song | on | With an API token when a visitor asks, and otherwise when the song is about to play |
| Requested song is played | off | When FPP starts a song that a visitor chose |
| Problems | on | Such as a lost connection during a show, and when it is solved |
| Least time between messages about songs | 10 minutes | Songs in between are left out. 0 tells about every one. The two kinds count apart |

## Brightness and volume of all controllers

| Option | Default | What it does |
| --- | --- | --- |
| Brightness | Together, with their differences | Not linked, together with their differences, or the same for all. Only there with the `fpp-brightness` plugin |
| Volume | Not linked | The same choices, for a show with sound from more than one controller |

You can also change these on the [dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#play). See [how the controllers go together](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#choose-how-the-controllers-go-together).

## Brightness by daylight

| Option | Default | What it does |
| --- | --- | --- |
| Follow | nothing | The sun, or a light sensor. Needs the `fpp-brightness` plugin |
| Light sensor | none | Any sensor that shows a number |
| Height of the sun, or reading, when it is dark | -6°, or 5 lx | The brightness is at its lowest from here on |
| Brightness when it is dark | 40% | |
| Height of the sun, or reading, in daylight | 5°, or 1000 lx | The brightness is at its highest from here on |
| Brightness in daylight | 100% | |

You can also change these on the [dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#brightness). The second page shows what the sun or your sensor says now. For sensors without lux, there is no default. How it works is under [Brightness](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#brightness-by-daylight), and also what the numbers mean [when your strings have a brightness and gamma in FPP](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#how-it-adds-up-with-the-brightness-in-fpp).

## After the show

| Option | Default | What it does |
| --- | --- | --- |
| Other automations that move with it | none | The automations on the card that run around the show move by themselves when you [change its times](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-and-end-of-a-show). Choose others here, up to two hours after the show. They need a trigger with a fixed time |

## Weather alerts

| Option | Default | What it does |
| --- | --- | --- |
| Send weather alerts | off | A message when rain, snow or wind is in the forecast for the next 24 hours |
| Forecasts | none | One or more weather entities with a forecast by the hour |
| Send messages to | nobody | These can be other phones than for the messages about the show |
| Rain, and its least chance | on, 50% | |
| Snow, and its least chance | on, 50% | |
| Wind, and from which speed | on, 25 mph or 40 km/h | Gusts count too |
| Quiet hours | on, 22:00 to 7:00 | No messages in between. What is still coming after them is told then |

You can also change these on the [dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#weather-alerts). See [Weather alerts](https://github.com/pdobrien/FalconPlayer-HA/wiki/Weather-alerts).

## Song names

| Option | Default | What it does |
| --- | --- | --- |
| Titles and artists from | Remote Falcon | Remote Falcon, the tags in the media file, or the file name. A song that is not there gets the next best name, in this order. Remote Falcon needs an [API token](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#add-an-api-token) |

This is for everything that names a song: the card, the media player, *Next item*, messages, events and the logs. See [Names and artwork of songs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#names-and-artwork-of-songs).

On the card, this is in the [settings of the player](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#settings-of-a-controller).

## Remote Falcon

Only when the plugin is on the player.

| Option | What it does |
| --- | --- |
| Remote Falcon API access token, API secret key | Shows requests as soon as visitors make them. See [how to get them](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#add-an-api-token) |

On the card, this is under **Plugins**, when you open **Remote Falcon**.

## Power, updates, MQTT and lights

On the card, the outlet is under [Controller power](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power), an ignored warning next to the controller, and the rest in the [settings of the controller](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#settings-of-a-controller).

| Option | Default | What it does |
| --- | --- | --- |
| Permanently powered | off | For a controller that never goes off. When it cannot be reached, that is always a problem |
| Outlet that powers this controller | none | A switch, light or toggle. While it is off, the controller is off on purpose, and not a problem. You can also choose it on the [dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power) |
| Update interval | 10 seconds | How often to ask the controller for its status, from 2 to 300 seconds. See [what it asks](https://github.com/pdobrien/FalconPlayer-HA/wiki/How-it-works#what-it-asks-and-how-often). [Out of step](https://github.com/pdobrien/FalconPlayer-HA/wiki/Entities#playing) needs 30 seconds or less |
| Use MQTT for instant updates | on | Does nothing until FPP [uses the same broker](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation#instant-updates-with-mqtt-optional) |
| MQTT topic | found by itself | Only needed when it is not found. It looks like `falcon/player/FPP` |
| Add a light for each model | off | See [Models as lights](https://github.com/pdobrien/FalconPlayer-HA/wiki/Models-as-lights). This can add many lights |
| Ignored warnings | none | Warnings of FPP that do not count as a problem. Only there when FPP has a warning, or when you ignored one before. The [Dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card) has the same choice next to each warning |
