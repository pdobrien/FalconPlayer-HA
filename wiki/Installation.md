## Requirements

- Home Assistant 2026.5.2 or later
- FPP 9.5 or later. Used with FPP 10.5.1 on PocketBeagle 2 and BeagleBone Black, and tested with 9.5.3 and 10.5.1. If a controller runs an older version, update it first.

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

Then add the [Dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card), and look at the [Options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options).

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
