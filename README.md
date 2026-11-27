# Watervoorraad-dienst

Kleine webdienst met **zelfgemaakte nepdata**: een gesimuleerd, fictief tuinbouwbedrijf (cursus, groep "watervoorraad").
Alleen Python-standaardbibliotheek; leest geen bestanden, bevat geen geheimen.
Berichten worden alleen gelezen en beantwoord, nooit uitgevoerd.

## Situatie

- **Regenwaterbassin** (1500 m3) met watermeter. Melding "te laag" / "te hoog"; grenzen instelbaar (standaard 25% en 90%).
- **Voorraadsilo osmosewater** (60 m3): stand in m3 en %. Melding laag bij 20%, hoog/vol bij 80%.
- **Osmose-installatie**: pompt bassinwater door de osmose naar de silo (4000 liter/uur, rendement 75%).
  Pomp **uit** bij een volle silo (80%), weer **aan** onder 70% (aanname). Stopt ook als het bassin onder 5% komt.
- De kas giet uit de silo (overdag ± 2,6 m3/uur, 's nachts ± 0,4).
- **Regen uit een fictief weerbericht** (zelf gegenereerd): elke dag is droog, buiig of regenachtig;
  per uur een neerslagkans en verwachte mm. Het kasdek (10.000 m2) vangt de regen op: 1 mm = 10 m3 naar het bassin.
- **Elke 5 seconden een nieuwe meting** (= 5 simulatieminuten; 1 echte minuut = 1 simulatie-uur).
  Elk antwoord bevat `meting_nr`, `meetmoment`, `interval_seconden` en `volgende_meting_over_seconden`,
  zodat een verzamelapp weet wanneer hij weer moet ophalen.

## Koppelingen met de andere groepen

Van andere diensten nemen we **alleen getallen** over; is een dienst onbereikbaar, dan gebruiken we een eigen reserve.
Status: `GET /koppelingen`. Adressen zijn in te stellen met omgevingsvariabelen (leeg = koppeling uit):

| Variabele | Dienst | Gebruik |
|-----------|--------|---------|
| `WEER_URL` | Weertomaat | neerslag per uur (`/api/weer/dag`) -> regen in het bassin; vorstwaarschuwing -> melding |
| `ENERGIE_URL` | Groep 4 Energie | stroomprijs (`/api/stroomprijs`) -> osmosepomp wacht boven 120 EUR/MWh zolang de silo boven 50% zit |
| `PLAAG_URL` | Groep 5 Plaagdetectie | RV + risicoscore (`/data`) -> nevelinstallatie (300 l/uur osmosewater) bij RV < 65% en risico >= 50 |
| `GROEP6_URL` | Groep 6 Waterdienst | bassin + silo (`/status`) -> ter vergelijking in `/data` en `/groep6` |
| `KLIMAAT_URL` | Dienst 2 Klimaatsensoren | RV per uur (dagprofiel) -> nevelinstallatie (eerst klimaat, anders RV van plaagdetectie); kasklimaat in `/data` |
| `WATERGIFT_URL` | Kasdata watergift | gift L/m2 per dag (`/api/dagoverzicht`) x 1 ha -> water uit de silo |

Weertomaat heeft data van 1 jan 2026 tot een week vooruit; loopt de simulatie verder, dan speelt hij het jaar opnieuw af.
Zakt het bassin onder 15%, dan vult de **suppletie** (leidingwater, 8 m3/uur) bij tot 30%.

Bij het starten worden de afgelopen 7 dagen voorgesimuleerd (`VOORSIM_DAGEN`), met het weer van Weertomaat en de actuele waarden van de andere groepen, zodat het dashboard meteen meerdere dagen toont.

## Starten

```
python app.py
```

Lokaal op http://127.0.0.1:8000. Op Render: start-opdracht `python app.py`; Render geeft zelf `PORT` mee.

## Op Render zetten

1. Maak op github.com een nieuwe **public** repository, bijv. `watervoorraad-dienst` (zonder README).
2. Kies "uploading an existing file" en sleep `app.py`, `README.md`, `render.yaml`, `requirements.txt` erin → Commit.
3. Op render.com: **New → Web Service** → kies de repository (of plak de publieke GitHub-URL).
   - Language: Python 3 · Build command: `pip install -r requirements.txt` · Start command: `python app.py`
   - Instance type: **Free** → Deploy.
4. Na een paar minuten krijg je een adres als `https://watervoorraad-dienst.onrender.com`. Test `/status`.

Let op: een gratis Render-dienst slaapt na ±15 minuten zonder bezoek. De eerste aanvraag daarna duurt ±1 minuut en de simulatie begint opnieuw.

## Adressen

| Methode | Adres           | Wat |
|---------|-----------------|-----|
| GET     | `/` of `/dashboard` | **visueel dashboard** in de browser (apps krijgen op `/` gewoon JSON; `/?format=json` forceert JSON) |
| GET     | `/historie`     | laatste 288 metingen (24 simulatie-uren) + uurwaarden van 14 dagen |
| GET     | `/dagoverzicht` | per dag: regen, gift, osmosewater, suppletie, nevel, stroom, min/max bassin en silo |
| GET     | `/data`         | alles: weer, bassin, silo, osmose, meldingen |
| GET     | `/bassin`       | watermeter bassin + grenzen + melding |
| GET     | `/silo`         | silo in m3 en %, melding laag/hoog |
| GET     | `/osmose`       | pompstatus, reden, liters vandaag/totaal |
| GET     | `/nevel`        | nevelinstallatie: aan/uit, reden, liters |
| GET     | `/groep6`       | bassin en silo van groep 6 naast die van ons |
| GET     | `/koppelingen`  | status per gekoppelde dienst (ok/fout, extern of reserve) |
| GET     | `/weerbericht`  | fictief weerbericht: regen nu, komende 24 uur, komende 3 dagen |
| GET     | `/meldingen`    | actieve meldingen + laatste gebeurtenissen |
| GET     | `/status`       | korte samenvatting |
| GET/POST| `/instellingen` | grenzen bassin, POST `{"bassin_min_procent": 25, "bassin_max_procent": 90}` |
| POST    | `/water-geven`  | `{"van": "groep ...", "liter": 2000}` (of `"m3": 2`) → silo zakt; max 10000 liter per keer |
| POST    | `/bericht`      | `{"van": "...", "tekst": "..."}` → `{"ontvangen": true, "antwoord": "..."}` |
| GET     | `/berichten`    | laatste 50 berichten (alleen in geheugen) |

Alle getallen zijn verzonnen. Na een herstart begint de simulatie opnieuw.
