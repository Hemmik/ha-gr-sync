# GR Sync for Home Assistant

A Home Assistant app (add-on) for the Ricoh GR III / GR IIIx.

Based on [gr-sync](https://github.com/kinto0/gr-sync) by Kyle Into (kinto0), MIT licensed:
the Bluetooth UUIDs and the wake sequence come from there.

**Status: 0.1.0, experimental.** It can pair with the camera, read its battery and wake
it over Bluetooth. It does not transfer photos yet and does not touch the host's Wi-Fi.
Not yet tested against a real camera.

## Install

1. In Home Assistant, open Settings → Apps → the app store → ⋮ → Repositories.
2. Add `https://github.com/Hemmik/ha-gr-sync`, then install **GR Sync** and start it.
3. Open the app's web page and follow [the instructions (Dutch)](gr_sync/DOCS.md).

Needs Home Assistant OS on hardware with Bluetooth, near the camera.
The interface is in Dutch.

## Roadmap

- Join the camera's Wi-Fi from a wired host and download new photos
- MQTT button and sensors
- Recognise new photos by more than their file name

## Credits

Protocol research, as credited by gr-sync: jeph/gr-photo, Grid (gridapp.eu),
fightZy/ricoh-gr-skill and Nielk74/ricoh-gr3-android.

## Tests

`pip install -r gr_sync/requirements.txt && python3 tests/test_flow.py` runs the app
against a simulated Bluetooth service on a private D-Bus (needs `dbus-daemon`).
