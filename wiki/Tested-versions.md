These are the versions that the integration was built against. Others may work as well. If something changed in a newer one, please [tell](https://github.com/pdobrien/FalconPlayer-HA/issues).

Last looked at on January 1, 2027, for version 0.40.0.

## What the columns mean

- **Real:** it runs in a real show.
- **Real software:** the real program, but without lights.
- **Simulated:** a stand-in that answers like the real thing, as far as that is known. Support for it is experimental.

## Home Assistant and FPP

| What | Version | How |
| --- | --- | --- |
| Home Assistant | 2026.12.4 | Real |
| Home Assistant | 2026.5.2 (the oldest supported), 2026.10.4 and 2026.12.3 | Real software, with the automatic tests |
| FPP | 10.6 on PocketBeagle 2, and 10.5.1 on PocketBeagle 2 and BeagleBone Black | Real |
| FPP | 9.5.3 (the oldest supported), 10.5.1 and 10.6 | Real software, in Docker with virtual capes |
| Remote Falcon plugin | 2026.10.17.01 | Real |
| Announcement Assistant | 1.1.5 | Real with FPP 10.6. Real software with 9.5.3, 10.5.1 and 10.6, in Docker without a speaker |
| [Effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects) | With FPP 9.5.3, 10.5.1 and 10.6 | Real software, by measuring what FPP sends over ArtNet. No real device yet |
| PulseMesh Connector | 1 and 2 | 2 is real, 1 is simulated |

## Controllers without FPP

| Controller | Firmware | Where the knowledge comes from |
| --- | --- | --- |
| Falcon F16V5, F48V5, F32V5 | Build 38 | Simulated, from recorded answers of a real one and what FPP 10.5.1 and xLights read |
| Falcon F16V4, F48V4 | 1.00 | Simulated, from recorded answers of a real one and what FPP 10.5.1 and xLights read |
| Falcon F16V3 | Not known | Simulated, from what FPP 10.5.1 reads |
| Genius and its [other names](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers#genius-and-its-other-names) | 2.3.12 | Simulated, from the maker's firmware, and what xLights and FPP 10.5.1 read |
| Genius with older firmware | 1.3.1 | Simulated, only what xLights reads: no current, fuses or test mode |
| Baldrick | Not known. The latest is 4.0 | Simulated, from what FPP 10.5.1 reads of older and newer firmware |
| WLED | Any that Home Assistant supports | Simulated, with the WLED integration of Home Assistant 2026.12.3 |

None of these has been tried on a real one yet. If you have one, please [tell how it works for you](https://github.com/pdobrien/FalconPlayer-HA/issues), with its firmware version.
