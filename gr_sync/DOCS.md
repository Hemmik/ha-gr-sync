# GR Sync

Testversie: koppelen, accu uitlezen en wekken. Foto's ophalen zit er nog niet in.

## Camera instellen

Onder **E6 Wireless Connection**:

- Bluetooth Setting → Action Mode: **On anytime**
- Smartphone Link → Image Transfer while Off: **On**

Haal de USB-kabel uit de camera: met kabel werkt de draadloze verbinding niet.

## Koppelen

1. Leg de camera bij de Home Assistant-computer.
2. Zet Bluetooth op je telefoon tijdelijk uit, zodat die de camera niet bezet houdt.
3. Start de koppelfunctie op de camera en kies **Koppelen** op de webpagina van de app.
4. Vul binnen 30 seconden de zes cijfers van het camerascherm in.

## Testen

- **Accu uitlezen** werkt ook als de camera uit staat.
- **Camera wekken** zet de camera in de weergavestand, met de lens ingeschoven. Zet hem
  daarna zelf uit of wacht op de automatische uitschakeling.

## Problemen

- *Camera niet gevonden, 0 andere apparaten*: Bluetooth van de computer werkt niet.
- *Camera niet gevonden, wel andere apparaten*: te ver weg, verkeerde instelling, of de
  camera heeft een andere naam. Pas dan `name_prefix` aan.
- *Koppelen mislukt steeds*: verwijder de oude koppeling op de camera en probeer opnieuw.
