# Watervoorraad-dienst

Kleine webdienst met **zelfgemaakte nepdata**: een gesimuleerd, fictief tuinbouwbedrijf (cursus, groep "watervoorraad").
Alleen Python-standaardbibliotheek; leest geen bestanden, bevat geen geheimen.
Berichten worden alleen gelezen en beantwoord, nooit uitgevoerd.

## Situatie

- **Regenwaterbassin** (600 m3) met watermeter. Melding "te laag" / "te hoog"; grenzen instelbaar (standaard 25% en 90%).
- **Voorraadsilo osmosewater** (60 m3): stand in m3 en %. Melding laag bij 20%, hoog/vol bij 80%.
- **Osmose-installatie**: pompt bassinwater door de osmose naar de silo (4000 liter/uur, rendement 75%).
  Pomp **uit** bij een volle silo (80%), weer **aan** onder 70% (aanname). Stopt ook als het bassin onder 5% komt.
- De kas giet uit de silo (overdag ± 2,6 m3/uur, 's nachts ± 0,4).
- Het **regent af en toe** (bui van 30 min tot 3 uur), dan stijgt het bassin.
- Versneld: 1 echte minuut = 1 simulatie-uur (`SIM_SNELHEID=60`).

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
| GET     | `/`             | overzicht van de adressen |
| GET     | `/data`         | alles: weer, bassin, silo, osmose, meldingen |
| GET     | `/bassin`       | watermeter bassin + grenzen + melding |
| GET     | `/silo`         | silo in m3 en %, melding laag/hoog |
| GET     | `/osmose`       | pompstatus, reden, liters vandaag/totaal |
| GET     | `/meldingen`    | actieve meldingen + laatste gebeurtenissen |
| GET     | `/status`       | korte samenvatting |
| GET/POST| `/instellingen` | grenzen bassin, POST `{"bassin_min_procent": 25, "bassin_max_procent": 90}` |
| POST    | `/water-geven`  | `{"van": "groep ...", "liter": 2000}` (of `"m3": 2`) → silo zakt; max 10000 liter per keer |
| POST    | `/bericht`      | `{"van": "...", "tekst": "..."}` → `{"ontvangen": true, "antwoord": "..."}` |
| GET     | `/berichten`    | laatste 50 berichten (alleen in geheugen) |

Alle getallen zijn verzonnen. Na een herstart begint de simulatie opnieuw.
