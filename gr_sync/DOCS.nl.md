# GR Sync

[English](DOCS.md)

Haalt nieuwe foto's van een Ricoh GR III / IIIx naar de mediamap. Er wordt nooit iets van de
camera gewist.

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

## Foto's ophalen

Druk op **Foto's ophalen**, op de webpagina of met de knop in Home Assistant (via MQTT).
De camera moet uit staan of in de weergavestand; in de opnamestand laat de app hem met rust.

- De **eerste keer** worden alleen de bestaande foto's genoteerd, niet opgehaald. Alles wat je
  daarna maakt, komt mee. Wil je toch alles, zet dan vóór de eerste keer `first_sync` op
  `everything`.
- De foto's staan in **Media → ricoh-gr**, in dezelfde mappen als op de camera.
- Een bestaande foto wordt nooit overschreven: een andere foto met dezelfde naam krijgt `_2`.
- Kaart geformatteerd en beginnen de nummers opnieuw? Haal dan één keer op vóórdat je de oude
  nummers weer bereikt, anders kan een foto met een oude naam worden overgeslagen.
- De app leent de wifi van de computer. Home Assistant moet daarom met een kabel verbonden zijn.

## Een andere map of een netwerkschijf

`folder` is een map binnen **Media**. Voor een schijf op een andere computer:

1. Deel een map op die computer.
2. Open in Home Assistant **Instellingen → Systeem → Opslag → Netwerkopslag toevoegen**. Kies
   gebruik **Media** en een korte naam, bijvoorbeeld `macmini`.
3. Zet `folder` op die naam, of op een submap zoals `macmini/ricoh`, en herstart de app.
   De webpagina laat dan zien dat de foto's naar de netwerkschijf gaan.

Is de schijf niet bereikbaar, dan wordt er niets opgehaald en blijft de camera uit. Na
thuiskomst van de camera blijft de app het om de tien minuten proberen.

## Automatisch ophalen

De app luistert of de camera in de buurt is; die zendt ook uit als hij uit staat. Is hij een uur
niet gezien en komt hij daarna terug, dan haalt de app na twee minuten nieuwe foto's op. Lukt dat
niet, bijvoorbeeld omdat je de camera nog gebruikt, dan probeert hij het om de tien minuten
opnieuw, hooguit zes keer. Foto's die je thuis maakt komen de eerstvolgende keer mee, of als je
op de knop drukt.

Een camera aan de USB-kabel of met een lege accu zendt niet uit en telt dus ook als weg.

## Na een vakantie

Heb je onderweg foto's met een andere app opgehaald? Dat kan de app niet weten. Is de camera twee
dagen of langer weg geweest (`ask_after_days`), dan telt hij daarom alleen de nieuwe foto's en
wacht hij. De sensor **Wachtende foto's** laat zien hoeveel het er zijn. Kies dan:

- **Foto's ophalen**: haalt ze gewoon op.
- **Overslaan**: noteert ze als opgehaald, zonder te kopiëren. Latere foto's komen weer mee.

**Overslaan** werkt ook op elk ander moment; de camera wordt dan even gewekt. Met een
automatisering op de sensor krijg je de vraag op je telefoon.

## De overdrachtslijst van de camera (experimenteel)

De camera houdt een lijst bij van over te zetten foto's, die telefoon-apps ook gebruiken. Met
`new_photos` op `camera` haalt de app alleen op wat daar nog open staat, en vinkt hij elke foto
daarna af. De foto blijft op je kaart. Na een vakantie vraagt hij dan niets meer.

- Zet **Auto Image Transfer** op de camera aan. Foto's van toen dat uit stond, staan er niet op;
  voeg ze toe met **File Transfer** in de weergavestand.
- Een foto die deze app heeft opgehaald, staat ook voor je telefoon-app niet meer open.

**Overdrachtslijst bekijken** op de webpagina laat zien wat erop staat, zonder iets te wijzigen.

## Testen

- **Accu uitlezen** werkt ook als de camera uit staat.
- **Camera wekken** zet de camera in de weergavestand, met de lens ingeschoven. Zet hem
  daarna zelf uit of wacht op de automatische uitschakeling.

## Problemen

- *Camera niet gevonden, 0 andere apparaten*: Bluetooth van de computer werkt niet.
- *Camera niet gevonden, wel andere apparaten*: te ver weg, verkeerde instelling, of de
  camera heeft een andere naam. Pas dan `name_prefix` aan.
- *Koppelen mislukt steeds*: verwijder de oude koppeling op de camera en probeer opnieuw.
