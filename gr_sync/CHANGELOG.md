# Changelog

## 0.7.2

- With the camera's list: Skip marks the waiting photos as transferred on the camera

## 0.7.1

- With the camera's list: older photos that you choose for transfer on the camera are copied too

## 0.7.0

- Experimental: use the camera's own transfer list (`new_photos: camera`), so photos that a phone
  app already took are not copied again. A copied photo is marked as transferred, never deleted
- A button to look at that list without changing anything

## 0.6.0

- After an absence of two days (adjustable) the app counts new photos and waits for you to choose
  between copying and skipping, in case you already copied them with another app
- New button to skip, and a sensor with the number of waiting photos

## 0.5.1

- Gives up within a minute or so when the camera does not answer, instead of keeping it on for minutes
- Clearer log and message in that case

## 0.5.0

- Choose the folder for the photos, also on a network drive
- Checks that the folder can be reached before waking the camera

## 0.4.0

- English and Dutch. The web page follows your browser; messages and sensor names follow the
  new `language` option

## 0.3.0

- Copies photos by itself when the camera returns after being away for an hour (adjustable)
- New sensor: camera at home
- Starts together with Home Assistant

## 0.2.1

- Resumes a photo when the Wi-Fi drops halfway
- Steadier Wi-Fi: no background scans and no power saving while copying
- Progress per photo; signal strength and speed in the log

## 0.2.0

- Copies photos over the camera's Wi-Fi to the media folder (jpg, dng or both)
- Button and sensors in Home Assistant through MQTT
- Battery as full / half / almost empty, because the camera only reports rough steps

## 0.1.0

- First test version: pairing, reading the battery and waking over Bluetooth
