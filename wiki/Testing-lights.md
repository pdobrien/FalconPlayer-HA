There are three ways to test:

- the **Test lights** block of the [Dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card), with arrows that walk along the ports and models
- the [Ports card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card), where each prop, port and receiver has its own button
- the entities on the device page

On the device page, choose **Test which lights** (all, a port or a model) and a **Test pattern**, then turn on **Test lights**. While the test runs, change either one to move on to the next port or model.

Ports are listed with the props that FPP has on them, such as *Port 45B: Tree 5*, and smart receivers have their letter. The brightness that is set for each string in FPP still applies.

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
