> **Experimental:** support for WLED boards has not been tested on real hardware yet, only with simulated boards. If you have one, please [tell how it works for you](https://github.com/pdobrien/FalconPlayer-HA/issues).

If FPP sends your show to WLED boards, you can add them to the show. Then you see on the card whether they are there, and you hear about it when one is not.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/wled.png" alt="Two WLED boards below the FPP controllers, one of them open" width="374">

## Add a board

1. When your show goes to a WLED board, the top of the dashboard card asks about it. If the board is not in Home Assistant yet, select **Set up**. That adds it to Home Assistant's own [WLED integration](https://www.home-assistant.io/integrations/wled/), which often has found it already.
2. Select **Add**. Within five minutes after you set it up, the card has it.
3. If the board has an outlet, choose it under [Outlet assignments](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power).

You can also add any other board that Home Assistant knows: open **Controllers** on the card and choose **Add a WLED board**. Both are only there for administrators.

This does not set up the lights themselves. In xLights, the board is a controller of its own, usually with the protocol DDP, and FPP gets it from there.

## What you see

Each board is a line below your controllers, with its number of LEDs, its Wi-Fi signal, and a link to its own page. Open it for the rest:

- **Current (estimate)** is what WLED calculates from the colors. It does not measure anything, so there are no fuses and no single ports, and nothing about a string that is partly dark.
- **Its own light** is what the board shows while there is no show. You can leave it off: WLED lights up when FPP begins to send, and goes dark again some seconds after the end. If you leave it on, the board goes back to its own effect after the show.
- **Take it out of the show** only takes it off this card. It stays in Home Assistant.

## What you hear about

In the [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show), during a show, and later in the [logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs) and the [history](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history):

- **It cannot be reached.** An FPP remote has its own copy of the show and goes on without the network. A WLED board has nothing, and shows only what arrives. So it stays dark, or stops.
- **It has no power,** when its outlet is off. Before and after the show, that is not a problem.
- **It ignores the show.** *Live override* is on, so WLED plays its own effects instead of what FPP sends. The card has a button to turn it off.

The check also mentions Wi-Fi of -70 dBm or less, because colors that arrive late make the lights stutter.

## How it works

The card asks about a board when FPP has a network output for it. It recognizes the board in Home Assistant by its address, or by its hardware address, which FPP 10 tells.

The integration never talks to the boards itself. It goes by the entities of Home Assistant's WLED integration: a board is gone when all of them have been unavailable for 30 seconds. The sensor for the Wi-Fi signal is off in Home Assistant at first, so adding a board turns it on. It takes about half a minute until it has a value.

Nothing here can tell whether FPP's data really arrives. If a board is fine on the card but dark, look at its page: during a show, WLED says there that it gets live data. FPP itself also warns when it cannot ping a board that it sends to, if you turned on monitoring for that output, and the card shows that warning at the player.
