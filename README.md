# GR Sync for Home Assistant

A Home Assistant app (add-on) for the Ricoh GR III / GR IIIx.

Based on [gr-sync](https://github.com/kinto0/gr-sync) by Kyle Into (kinto0), MIT licensed:
the Bluetooth UUIDs and the wake sequence come from there.

**Status: experimental.** Pairing, waking and copying photos work on a real GR IIIx with
Home Assistant OS on a Raspberry Pi 4. Other hardware is untested; the GR IV is not supported.

What a sync does:

1. Wakes the camera over Bluetooth and switches its Wi-Fi on.
2. Borrows the host's Wi-Fi through NetworkManager. Home Assistant itself must be on a
   network cable; the app refuses to run otherwise.
3. Copies new photos to the media folder or a network drive. **Nothing is ever deleted from the camera.**
4. Lets the camera switch off and gives the Wi-Fi back.

It syncs on demand, and by itself when the camera returns after having been away for an hour.
With an MQTT broker, Home Assistant gets a button and sensors.

## Install

1. In Home Assistant, open Settings → Apps → the app store → ⋮ → Repositories.
2. Add `https://github.com/Hemmik/ha-gr-sync`, then install **GR Sync** and start it.
3. Open the app's web page and follow [the instructions](gr_sync/DOCS.md).

Needs Home Assistant OS on hardware with Bluetooth, Wi-Fi and a network cable, near the camera.
The app speaks English and Dutch ([Nederlandse handleiding](gr_sync/DOCS.nl.md)).

## Credits

The transfer list endpoints were confirmed in [GRKit](https://github.com/ahonn/GRKit) (no code
used). Protocol research, as credited by gr-sync: jeph/gr-photo, Grid (gridapp.eu),
fightZy/ricoh-gr-skill and Nielk74/ricoh-gr3-android.

## Tests

`pip install -r gr_sync/requirements.txt && python3 tests/test_flow.py` runs the app
against a simulated camera, BlueZ and NetworkManager (also needs `pip install amqtt`
and `dbus-daemon`).
