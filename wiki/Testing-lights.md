There are three ways to test:

- the **Display testing** block of the [Dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card), with arrows that walk along the ports and models
- the [Ports card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card), where each prop, port and receiver has its own button
- the entities on the device page

On the device page, choose **Test which lights** (all, a port or a model) and a **Test pattern**, then turn on **Test lights**. While the test runs, change either one to move on to the next port or model.

Ports are listed with the props that FPP has on them, such as *Port 45B: Tree 5*, and smart receivers have their letter. The brightness that is set for each string in FPP still applies, and so does the level of the `fpp-brightness` plugin.

A test is drawn over the show and runs until you stop it. In automations, use `fpp.test_lights`, which can stop by itself:

```yaml
action: fpp.test_lights
target:
  entity_id: media_player.fpp
data:
  ports: 1, 2, 45B
  pattern: white
  duration: "00:05:00"
```

Leave out `ports` and `models` to test everything. `fpp.stop_test` ends a test.

All fields are listed under [actions](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#test-lights).

## How it works

This is FPP's own channel test, started with its commands *Test Start* and *Test Stop*. The integration looks up which channels belong to a port or model, and gives FPP those channels.

- **Everything outside those channels** keeps showing the sequence, so you can test one prop during a show.
- **One at a time.** FPP has a single test. A new one replaces the old one on that controller, also one that you started on FPP's own page.
- **RGBW pixels** use only their white LED for white, so you can see whether it works. This needs a test of ports or models that are all RGBW. When you test everything at once, or a mix, all lights are treated as RGB.
- **What you see is what the pixels get.** The test goes through the color order, brightness and gamma of the string. So when red shows as green, the color order in FPP is wrong.
- **MultiSync does not matter.** A test runs on the controller where you start it, not on its remotes.

See [What happens to a frame](https://github.com/pdobrien/FalconPlayer-HA/wiki/How-it-works#what-happens-to-a-frame) for what is drawn over what.
