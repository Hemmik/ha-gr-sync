# GR Sync

Copies new photos from a Ricoh GR III / IIIx to the media folder. Nothing is ever deleted from
the camera. [Nederlandse handleiding](https://github.com/Hemmik/ha-gr-sync/blob/main/gr_sync/DOCS.nl.md)

Tested on a GR IIIx with a Raspberry Pi 4. The GR III should work too. The GR IV pairs in a
different way and is not supported.

## Camera settings

Under **E6 Wireless Connection**:

- Bluetooth Setting → Action Mode: **On anytime**
- Smartphone Link → Image Transfer while Off: **On**

Unplug the USB cable: the camera's wireless functions do not work while it is connected.

## Pairing

1. Put the camera near the Home Assistant computer.
2. Switch Bluetooth on your phone off for a moment, so it does not keep the camera busy.
3. Start pairing on the camera and choose **Pair** on the app's web page.
4. Enter the six digits on the camera screen within 30 seconds.

## Copying photos

Press **Copy photos**, on the web page or with the button in Home Assistant (needs MQTT).
The camera must be off or in playback mode; the app leaves it alone in capture mode.

- The **first time**, existing photos are only noted, not copied. Everything you take after that
  is. To copy everything, set `first_sync` to `everything` before the first time.
- Photos are in **Media → ricoh-gr** (see below to change that), in the same folders as on the camera.
- An existing photo is never overwritten: another photo with the same name gets `_2`.
- Formatted the card, and numbering starts again? Copy once before you reach the old numbers,
  or a photo with an old name may be skipped.
- The app borrows the computer's Wi-Fi, so Home Assistant must be on a network cable.
- The media folder is not part of every Home Assistant backup. Check yours.

## Another folder or a network drive

`folder` is a folder inside **Media**. To use a drive on another computer:

1. Share a folder on that computer.
2. In Home Assistant, open **Settings → System → Storage → Add network storage**. Choose usage
   **Media** and a short name, for example `macmini`.
3. Set `folder` to that name, or to a subfolder such as `macmini/ricoh`, and restart the app.
   The web page then shows that photos go to the network drive.

When the drive is unreachable, nothing is copied and the camera is not woken. After the camera
came home, the app keeps trying every ten minutes.

## Automatic copying

The app listens for the camera, which broadcasts even while switched off. When it has not been
heard for an hour and then returns, new photos are copied after two minutes. If that fails, for
instance because you are still using the camera, the app tries again every ten minutes, up to six
times. Photos taken at home come along the next time, or when you press the button.

A camera on its USB cable or with an empty battery does not broadcast, so it counts as away.

## After a holiday

Did you copy photos with another app while travelling? The app cannot know that. So when the
camera has been away for two days or more (`ask_after_days`), it only counts the new photos and
waits. The sensor **Waiting photos** shows how many. Then choose:

- **Copy photos**: copies them as usual.
- **Skip**: marks them as copied without copying. Photos taken later are copied again.

**Skip** also works at any other time; it then wakes the camera to see what is on it. An
automation on the sensor can send the question to your phone.

## The camera's transfer list (experimental)

The camera keeps a list of photos to transfer, shared by phone apps such as Image Sync. With
`new_photos` set to `camera`, the app copies only photos that still wait on that list, and marks
each one as transferred afterwards. The photo stays on the card. It then no longer asks after a
holiday.

- Turn on **Auto Image Transfer** on the camera. Photos taken while it is off are not on the list;
  to add one, choose **File Transfer** in playback.
- A photo that this app copied no longer waits for your phone app either.

**Check transfer list** on the web page shows what is on the list, without changing it.

## Battery

'On anytime' slowly drains the camera's battery, and every copy takes some more. The camera only
reports rough steps: full, half or almost empty.

## Problems

- *Camera not found, 0 other devices*: Bluetooth on the computer does not work.
- *Camera not found, but other devices were*: too far away, a wrong setting, or the camera has
  another name. In that case change `name_prefix`.
- *Pairing keeps failing*: remove the old pairing on the camera and try again.
