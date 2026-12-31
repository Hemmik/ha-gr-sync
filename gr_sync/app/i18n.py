"""English is the source language; NL holds the Dutch texts."""
from __future__ import annotations

language = "en"

NL = {
    # results, errors and status
    "capture": "opname",
    "playback": "weergave",
    "standby (Bluetooth)": "slaapstand (Bluetooth)",
    "unknown": "onbekend",
    "Full": "Vol",
    "Half": "Half",
    "Almost empty": "Bijna leeg",
    "Ready": "Gereed",
    "Busy": "Bezig",
    "Stopped": "Gestopt",
    "Failed: %s": "Mislukt: %s",
    "Camera not found, but %d other Bluetooth devices were. Move it closer, unplug its USB cable and check 'On anytime'.":
        "Camera niet gevonden; wel %d andere Bluetooth-apparaten gezien. Leg hem dichterbij, haal de USB-kabel eruit en controleer 'On anytime'.",
    "Paired": "Gekoppeld",
    "Pairing forgotten. Remove it on the camera too if needed.": "Koppeling vergeten. Verwijder hem zo nodig ook op de camera.",
    "Not paired yet": "Nog niet gekoppeld",
    "Battery %s, mode: %s, Wi-Fi name: %s": "Accu %s, stand: %s, wifi-naam: %s",
    "The camera was already on": "Camera stond al aan",
    "The camera is awake": "Camera is wakker",
    "The camera accepted the wake command but stayed in standby": "Wekopdracht geaccepteerd, maar de camera bleef in slaapstand",
    "The camera is on in capture mode. Switch it off and try again.": "De camera staat aan in de opnamestand. Zet hem uit en probeer opnieuw.",
    "%d new on the camera: copy or skip?": "%d nieuw op de camera: ophalen of overslaan?",
    "Skipped: %d. From now on, new photos are copied.": "Overgeslagen: %d. Vanaf nu haal ik nieuwe foto's op.",
    "Copy or skip %d photos?": "%d foto's: ophalen of overslaan?",
    "The camera refused its transfer list (%s)": "De camera weigerde de overdrachtslijst (%s)",
    "%d files on the camera; on its transfer list %d waiting and %d transferred":
        "%d bestanden op de camera; op de overdrachtslijst staan er %d open en %d als overgezet",
    "Waking the camera": "Camera wekken",
    "Connecting to the camera": "Verbinden met camera",
    "Done: existing photos skipped. From now on, new photos are copied.": "Klaar: bestaande foto's overgeslagen. Vanaf nu haal ik nieuwe foto's op.",
    "No new photos": "Geen nieuwe foto's",
    "1 new photo copied": "1 nieuwe foto opgehaald",
    "%d new photos copied": "%d nieuwe foto's opgehaald",
    ", %d left for next time": ", nog %d voor de volgende keer",
    "Photo %d of %d (%d%%)": "Foto %d van %d (%d%%)",
    "This computer has no usable Wi-Fi": "Deze computer heeft geen bruikbare wifi",
    "Home Assistant itself uses this Wi-Fi; connect a network cable first": "Home Assistant gebruikt deze wifi zelf; sluit eerst een netwerkkabel aan",
    "The camera's Wi-Fi did not appear": "De wifi van de camera verscheen niet",
    "The camera refused the Wi-Fi connection": "De camera weigerde de wifi-verbinding",
    "Connecting to the camera's Wi-Fi took too long": "Verbinden met de wifi van de camera duurde te lang",
    "Unexpected network address on the camera's Wi-Fi": "Onverwacht netwerkadres op de wifi van de camera",
    "The camera does not answer. Switch it off and on, or take the battery out for a moment, and try again.":
        "De camera geeft geen antwoord. Zet hem uit en aan, of haal de accu er even uit, en probeer opnieuw.",
    "Too little disk space (less than 2 GB free)": "Te weinig schijfruimte (minder dan 2 GB vrij)",
    "The camera's Wi-Fi kept dropping. Move the camera closer to the computer and try again.":
        "De wifi-verbinding met de camera viel steeds weg. Leg de camera dichter bij de computer en probeer opnieuw.",
    "The network drive for the photos is not connected": "De netwerkschijf voor de foto's is niet verbonden",
    "Cannot write to the photo folder: %s": "Kan niet schrijven naar de fotomap: %s",
    "The photo folder does not respond": "De fotomap reageert niet",
    # entities
    "Copy photos": "Foto's ophalen",
    "Status": "Status",
    "Skip": "Overslaan",
    "Waiting photos": "Wachtende foto's",
    "Last sync": "Laatste sync",
    "New photos last sync": "Nieuwe foto's laatste sync",
    "Home": "Thuis",
    "Battery": "Accu",
    # log
    "Could not mark %s as transferred: %s": "Kon %s niet als overgezet markeren: %s",
    "Camera list, %s: %d %s": "Cameralijst, %s: %d %s",
    "Skipped %d not on the camera's transfer list: already transferred, or taken with Auto Image Transfer off":
        "%d overgeslagen die niet op de overdrachtslijst staan: al overgezet, of gemaakt met Auto Image Transfer uit",
    "The camera is back after a long time; counting new photos in %d minutes":
        "Camera is terug na lange tijd; over %d minuten tel ik de nieuwe foto's",
    "No photo list yet (%s)": "Nog geen fotolijst (%s)",
    "Photos go to the network drive: %s": "Foto's gaan naar de netwerkschijf: %s",
    "Photos go to the media folder: %s": "Foto's gaan naar de mediamap: %s",
    "GR Sync %s started": "GR Sync %s gestart",
    "Already busy; command skipped": "Al bezig; opdracht overgeslagen",
    "Failed: %s: %s": "Mislukt: %s: %s",
    "Looking for the camera (up to %d s)...": "Zoeken naar de camera (max. %d s)...",
    "Found: %s (%s)": "Gevonden: %s (%s)",
    "Pairing...": "Koppelen...",
    "Removing it from Bluetooth: %s": "Verwijderen uit Bluetooth: %s",
    "Attempt %d/%d failed: %s": "Poging %d/%d mislukt: %s",
    "Raw values: battery=%s mode=%s": "Ruwe waarden: accu=%s stand=%s",
    "Mode before waking: %s": "Stand voor wekken: %s",
    "Mode after waking: %s": "Stand na wekken: %s",
    "Bluetooth dropped after waking (%s); going on with Wi-Fi": "Bluetooth viel weg na het wekken (%s); door met wifi",
    "The camera is switching off": "Camera gaat uit",
    "The camera asks for a code: enter the six digits on its screen": "De camera vraagt om een code: vul de zes cijfers van het camerascherm in",
    "Enter this code on the camera: %06d": "Vul deze code in op de camera: %06d",
    "Enter this code on the camera: %s": "Vul deze code in op de camera: %s",
    "Wi-Fi attempt %d/3: %s": "Wifi-poging %d/3: %s",
    "Waiting for the camera's Wi-Fi (%s)...": "Wachten op de wifi van de camera (%s)...",
    "Camera signal: %d%%": "Signaal van de camera: %d%%",
    "Connected to the camera's Wi-Fi": "Verbonden met de wifi van de camera",
    "Home Assistant's Wi-Fi is back on its own network": "Wifi van Home Assistant teruggezet op het eigen netwerk",
    "Restoring the Wi-Fi: %s (NetworkManager retries by itself)": "Wifi terugzetten: %s (NetworkManager probeert het zelf opnieuw)",
    "%d files on the camera": "%d bestanden op de camera",
    "%s: %.1f MB in %.0f s (%.0f kB/s)": "%s: %.1f MB in %.0f s (%.0f kB/s)",
    "%s interrupted at %.1f of %s MB (%s)": "%s onderbroken op %.1f van %s MB (%s)",
    "No MQTT found: the button and sensors in Home Assistant are missing": "Geen MQTT gevonden: de knop en sensoren in Home Assistant ontbreken",
    "MQTT: %s; retrying in 30 s": "MQTT: %s; over 30 s opnieuw",
    "Connected to MQTT": "Verbonden met MQTT",
    "The camera is back; copying new photos in %d minutes": "Camera is terug; over %d minuten haal ik nieuwe foto's op",
    "Camera not seen for %d minutes": "Camera al %d minuten niet gezien",
    "Trying again in 10 minutes": "Over 10 minuten opnieuw",
    "Giving up on the automatic sync": "Automatisch ophalen opgegeven",
    "Cannot listen for the camera: %s": "Luisteren naar de camera lukt niet: %s",
}


def tr(text: str, *args) -> str:
    if language == "nl":
        text = NL.get(text, text)
    return text % args if args else text


def translate_log(record) -> bool:
    if language == "nl":
        record.msg = NL.get(record.msg, record.msg)
    return True
