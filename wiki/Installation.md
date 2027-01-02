## Requirements

- Home Assistant 2026.5.2 or later
- FPP 9.5 or later. Used with FPP 10.6 on PocketBeagle 2 and 10.5.1 on BeagleBone Black, and tested with 9.5.3, 10.5.1 and 10.6. If a controller runs an older version, update it first.

Falcon, Kulp and other pixel controllers work when they run FPP themselves. You can also [add those without FPP](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers), such as a Falcon F16V4 or a Genius, to see whether they are there and fine. [WLED boards](https://github.com/pdobrien/FalconPlayer-HA/wiki/WLED) work through Home Assistant's own integration. Both are experimental, and have not been tested on real hardware yet. See [Tested versions](https://github.com/pdobrien/FalconPlayer-HA/wiki/Tested-versions).

## Install

[![Open this repository in your Home Assistant Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=pdobrien&repository=FalconPlayer-HA&category=integration)

1. Go to **Settings > Marketplace** and search for **Falcon Player**, or select the button above. Install **Falcon Player (FPP) Show Control**. Before Home Assistant 2026.11, search for it in HACS.
2. Download the integration and restart Home Assistant.
3. Go to **Settings > Devices & services**. Your controllers appear as discovered. If one does not, select **Add integration**, search for **Falcon Player**, and enter its address.

To install without either store, copy `custom_components/fpp` to the `custom_components` folder of your configuration and restart. Home Assistant does not tell you about new versions then. GitHub can: select **Watch > Custom > Releases** on the page of the project.

## Add your controllers

Controllers on the same network appear by themselves, and each one also finds the others it knows through MultiSync. Add all of them, players and remotes, so that Home Assistant can tell when one is missing or does not play along.

FPP announces itself on the network with mDNS, as `_fppd._udp`. That does not cross to another VLAN or subnet by itself. When Home Assistant is on another one, enter the address of one controller, and it still finds the others through MultiSync, as long as it can reach them. It only needs HTTP to your controllers, on port 80, and port 8089 on the player for PulseMesh.

If the controller's web page has a password, you are asked for it.

An IP address that your router reserves for the controller is the most reliable. A name that ends in *.local* works too: when it cannot be looked up for a moment, the last address is used. To change the address later, open the menu of the controller's entry under **Settings > Devices & services > Falcon Player (FPP) Show Control** and select **Reconfigure**.

## Initial setup

This takes about ten minutes, and everything happens in your browser. A computer is easier than a phone for it. In the end, you have a dashboard of its own for your show with two tabs: **Show** for every evening, and **Ports** for building, testing and repairs.

The names below are those of Home Assistant 2026.12. Other versions may call some of them a little differently.

### 1. Make a dashboard

1. Go to **Settings > Dashboards**, and select **Add dashboard**, then **New dashboard from scratch**.
2. Call it, for example, **Light show**. You can also choose an icon, such as `mdi:string-lights`. Leave **Add to sidebar** on, and select **Create**.
3. Open **Light show** in the sidebar, and select the pencil at the top right to edit it.

### 2. Add the Show tab

1. Select the **+** next to the tabs.
2. Under **Layout**, choose **Panel (single card)**. Then the card gets all the width, and arranges its blocks in up to four columns.
3. Enter **Show** as the title, and select **Save**.
4. Select **Add card**, then **By card**, and search for **falcon**. Choose **Falcon Player**. If it is not there, reload the page in your browser.
5. The settings of the card open. It has found your player by itself. Select **Save** for now: the blocks come in [step 4](#4-choose-your-blocks).

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/setup-tab.png" alt="The settings of a new tab, with the layout Panel and the title Show" width="480">

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/setup-card.png" alt="Both cards, found with the word falcon" width="480">

### 3. Add the Ports tab

1. Select the **+** next to the tabs again. Choose **Panel (single card)**, enter **Ports** as the title, and select **Save**.
2. Select **Add card**, then **By card**, search for **falcon**, and choose **Falcon Player ports**. There is nothing to set, so select **Save**.
3. Select the empty first tab that came with the dashboard, then the pencil next to its name, and **Delete view**.

Select **Done** at the top right, and look at both tabs.

### 4. Choose your blocks

The card has a block for everything, and you do not need all of them. Edit the dashboard again with the pencil, and select **Edit** below the card. Under **Blocks**:

- **Order:** drag them. The first ones come first on a phone, and on a wide screen they are at the top.
- **Leave one out:** select the **x** on it.
- **Bring one back:** select **Add**.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/setup-blocks.png" alt="The settings of the card, with all blocks on the left, and how it will look on the right" width="480">

A block without anything to show stays away by itself, for example **Cameras** until you choose one, or **Plugins** without any. To only close a block, leave it in and select its title on the card. Your browser remembers that.

| Block | What it is for |
| --- | --- |
| [Current status](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#current-status) | The song that plays, what comes next, and everything that is wrong. Best as the first one |
| [Play](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#play) | Start a playlist or sequence, pause, skip, stop, and run command presets |
| [PSAs](https://github.com/pdobrien/FalconPlayer-HA/wiki/PSAs) | Short announcements between the songs, with a tap or by themselves |
| [Effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects) | Snow, fog and bubble machines, moving heads and relays. Leave it out if you have none |
| [Show timing](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#show-timing) | When the next show is, and making it longer, moving it or skipping it |
| [Volume](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#volume) | The volume of the player, or of all controllers |
| [Brightness](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness) | How bright the lights are, also by the daylight. Needs the plugin `fpp-brightness` in FPP |
| [Preshow check](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) | Looks before each show whether everything is ready, and sends you messages |
| [Weather alerts](https://github.com/pdobrien/FalconPlayer-HA/wiki/Weather-alerts) | Rain, snow and wind in the next 24 hours, with messages to your phone |
| [Sensors](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#sensors) | People and cars that your cameras see, or your weather station. Appears once you choose some |
| [Home Assistant entities](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#home-assistant-entities) | The outlets that power your controllers, other switches and lights, and your automations |
| [Cameras](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#cameras) | Pictures of your display. Appears once you choose a camera |
| [Controllers](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controllers) | Each controller with its temperature, voltage, Wi-Fi, ports and settings |
| [Plugins](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins) | Remote Falcon, PulseMesh and Tailscale, if FPP has them |
| [Display testing](https://github.com/pdobrien/FalconPlayer-HA/wiki/Testing-lights) | Light up a port, a model or everything, in a color or pattern |
| [Run command](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#run-command) | Every command of FPP and its plugins. For those who know FPP well |
| [Show history](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history) | Every show of the season: what played, how often, and what went wrong |
| [Logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs) | What happened this evening, the newest first |
| [Help](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#help) | Questions and answers, and reporting a problem |

Not sure? Leave all of them in for a few evenings, and then take out what you never open. Nothing is lost when a block is gone: its settings stay, and a check or an alert that you turned on goes on.

### 5. Choose what else belongs to your show

Further down in the same settings:

- **Outlets and switches:** the smart plugs of your controllers, and lights that should be off during the show
- **Automations:** only those of your show. They move with it when you change its start or end
- **Sensors,** **Cameras and pictures,** and **Weather,** if you have them

Select **Save**, then **Done**.

### 6. The first settings on the card

Everything else is set on the card itself, where you need it. These are worth a minute before your next show:

1. **New controllers found** at the top: your show also goes to other controllers. Select **Add all**, or choose.
2. **Home Assistant entities > Outlet assignments:** which outlet powers which controller. Then one without power is *off*, and not a problem. Skip this if yours are always on.
3. **Preshow check:** it looks at everything half an hour before each show. Choose the phone that gets the messages.
4. **Plugins > Remote Falcon > API token,** if you use Remote Falcon: song requests and titles right away. [How to get one](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#add-an-api-token)
5. **Weather alerts:** choose your forecasts and the phone.

On the **Ports** tab, select the light bulb next to a prop to see whether it is the one that you think it is.

More about both: [Dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card), [Ports card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card) and [Options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options).

## Instant updates with MQTT (optional)

Without MQTT, changes show up within 10 seconds. You can change that interval in the integration's options.

For instant updates, connect FPP to the broker that Home Assistant uses:

1. In FPP, open **Status/Control > FPP Settings > MQTT**.
2. Enter the broker's host, port, username and password. A topic prefix is optional.
3. Leave the publish frequencies at 0. They are not needed.
4. Restart FPPD when FPP asks for it.

The integration reads the topic from FPP, so there is nothing to set in Home Assistant. No FPP plugin is needed. Messages only tell it that something changed, and it then asks FPP over HTTP. See [What MQTT adds](https://github.com/pdobrien/FalconPlayer-HA/wiki/How-it-works#what-mqtt-adds).

## Update

Update in **Settings > Marketplace**, or in HACS before Home Assistant 2026.11, and restart Home Assistant. Then reload the page in your browser. If a new button is missing, reload without the cache: Ctrl+F5, or Cmd+Shift+R on a Mac. What is new is in the [releases](https://github.com/pdobrien/FalconPlayer-HA/releases).

## Remove

Delete each controller under **Settings > Devices & services > Falcon Player (FPP) Show Control**, and take the cards off your dashboards. Then remove the integration in the Marketplace or HACS, and restart Home Assistant. Nothing is installed on your controllers. If you turned props off on the [Ports card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card), turn them on again first.
