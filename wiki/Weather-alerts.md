A message on your phone when rain, snow or strong wind is in the forecast for the next 24 hours. So there is time to take in the inflatables, cover what is not waterproof, or keep the lights off.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/weather.png" alt="The block on the card, with rain and wind expected" width="390">

## Set it up

1. Open **Weather alerts** on the dashboard card and turn it on.
2. Choose what you want to hear about: rain and snow from a certain chance, and wind from a certain speed. Gusts count as wind.
3. Choose the forecasts and the phones, and select **Save**.

If something is expected already, you get a message right away, unless it is in the quiet hours. **Send a test message** shows that messages arrive.

The same settings are in the [options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#weather-alerts) of the player. Only an administrator can change them. If the block is missing, your card has its own list of blocks: add it in the settings of the card. There you can also choose a weather entity, and the block shows the weather now, too.

## Which forecasts

It uses the weather integrations that you have in Home Assistant, if they have a forecast by the hour. The card tells which integration each one is from and what it knows, because none of them knows everything. Choose more than one to fill the gaps. For example:

| Integration | Chance of rain | Amount of rain | Wind | Gusts |
| --- | --- | --- | --- | --- |
| Met.no, which Home Assistant sets up by itself | | Yes | Yes | In some regions |
| National Weather Service (United States) | Yes | | Yes | |
| Open-Meteo, free and without an account | | Yes | Yes | Yes, since Home Assistant 2026.10 |

With several forecasts:

- **One is enough.** You get a message when any of them expects it.
- **Without a chance,** a forecast counts when it expects at least 0.1 mm in an hour. So a forecast like that can tell about rain while another one gives it 20%. If you hear about rain too often, only choose forecasts with a chance.

The National Weather Service integration puts your coordinates in the name of its entity, and the card shows that name. Rename the entity if you want to share a screenshot.

## When you get a message

It looks every 15 minutes, all year, whether your controllers are on or not. To stop it after the season, turn it off.

You hear about each thing once. When the forecast changes a bit, or goes back and forth, you do not hear about it again. You do when:

- there is another spell of rain, snow or wind, at least three hours after the one you know about
- it comes at least three hours earlier than you were told
- the wind gets at least a quarter stronger than you were told
- you change the settings

In the **quiet hours** there are no messages. They are from 10 PM until 7 AM, and you can choose other times or turn them off. What is still coming after them is told then, within 15 minutes.

A message looks like this:

> **Weather alert**<br>
> Snow from midnight until 5 AM (60% chance).<br>
> Wind up to 24 mph, with gusts up to 43 mph from 1 AM until 11 AM (strongest around 6 AM).

It ends with *also during the show* when that is so, and it leaves out the end when that is more than about a day away. Less than three hours without rain in between counts as one spell. The chance is the highest of all hours and forecasts.

## How it works

Home Assistant's action `weather.get_forecasts` gives the forecast of each integration, so nothing else is asked from the internet than what your weather integrations do already.

- **Rain or snow** comes from the condition of each hour. A forecast has only one condition for an hour, and that can be something else, such as wind. If there is a chance or an amount of rain then, the temperature decides: 1 °C (34 °F) or colder is snow. Rain with snow counts as both.
- **The amount of rain** is that of the forecast that expects the most. For snow there is none, because forecasts give the water in it, and not how deep it gets.
- **What you were told** is kept for each kind of weather: when it starts and ends, and how strong the wind is. That is what each new forecast is compared with, also after a restart of Home Assistant. When the forecast takes it back and it returns later, it is still the same.
- **When a forecast does not answer,** its last one still counts, for as long as it reaches.
- **During a show** comes from the schedule of FPP, which Home Assistant remembers while the controllers are off.
- **Units** are converted. The wind is in mph in the United States and the United Kingdom, and in km/h elsewhere.

## In an automation

Each message is also the event `fpp_weather_alert`. This turns off the inflatables when strong wind is on its way:

```yaml
triggers:
  - trigger: event
    event_type: fpp_weather_alert
conditions:
  - condition: template
    value_template: >-
      {{ trigger.event.data.alerts | selectattr('kind', 'eq', 'wind') | list | count > 0 }}
actions:
  - action: switch.turn_off
    target:
      entity_id: switch.inflatables
```

What is in it is under [events](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#events).
