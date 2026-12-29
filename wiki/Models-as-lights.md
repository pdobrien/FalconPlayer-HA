Turn on **Add a light for each model** in the [settings of the controller](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#settings-of-a-controller) on the dashboard card to get an RGB light for every model, with FPP's and WLED's effects. Use it for a porch light color or for lighting outside the season. The light is drawn over the show until you turn it off.

FPP does not report the color of a model, so Home Assistant shows the last one it set. Models with a comma in their name are left out.

A show with many models gets as many lights. Everything that turns on all lights, such as a voice command, then also turns on these. That is why this is off at first.

## How it works

These are FPP's *pixel overlay models*, which xLights uploads with **FPP Connect**. If a model is missing, upload the models again.

| In Home Assistant | FPP command |
| --- | --- |
| Turn on with a color | `Overlay Model Fill`, with the brightness worked into the color |
| Choose an effect | `Overlay Model Effect`, with FPP's defaults, and your color as its first color |
| Turn off | `Overlay Model Clear`, then `Overlay Model State` with *Disabled*, which gives the model back to the show |

The light covers the sequence completely while it is on. Only a light test goes over it, and a prop that you turned off stays dark. The level of the `fpp-brightness` plugin applies to it as well. FPP forgets all of this when it restarts.
