"""Watervoorraad-dienst: kleine webdienst met een gesimuleerd (nep)tuinbouwbedrijf.

Situatie (alles verzonnen):
- Regenwaterbassin met watermeter. Melding bij te hoog/te laag; die grenzen zijn instelbaar.
- Voorraadsilo met osmosewater: stand in m3 en %. Laag = 20%, vol/hoog = 80%.
- Osmose-installatie: pompt water uit het bassin, zuivert het en vult de silo.
  Pomp gaat UIT als de silo vol is (80%) en weer AAN onder 70% (aanname).
  Pomp stopt ook als het bassin bijna leeg is (droogloopbeveiliging, onder 5%).
- De kas giet uit de silo (overdag meer dan 's nachts).
- Regen komt uit een zelf gegenereerd (fictief) weerbericht: per dag droog, buiig of
  regenachtig, per uur een neerslagkans en mm. Kasdek 10.000 m2: 1 mm = 10 m3 naar het bassin.

Elke 5 seconden komt er een nieuwe meting binnen (achtergrondthread); de simulatie loopt
versneld: 1 echte minuut = 1 simulatie-uur (SIM_SNELHEID=60).

Cursusregels: alleen nepdata, leest geen bestanden, geen geheimen,
berichten worden alleen gelezen en beantwoord, nooit uitgevoerd.

Starten:  python app.py   (poort 8000, of de PORT-variabele van Render)
"""

import json
import os
import random
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

GROEP = "watervoorraad"
BEDRIJF = "Tuinbouwbedrijf (fictief)"
VERSIE = "2.0"
SIM_SNELHEID = float(os.environ.get("SIM_SNELHEID", "60"))  # simulatieseconden per echte seconde
STAP_MIN = 1  # simulatiestap in minuten
MAX_INHAAL_MIN = 2 * 24 * 60  # na lange stilte niet meer dan 2 simulatiedagen inhalen

MAX_BERICHT_BYTES = 4096
MAX_TEKST = 500
MAX_GEVEN_LITER = 10000
MEET_INTERVAL = 5  # elke 5 echte seconden een nieuwe meting (= 5 simulatieminuten)

# Vaste (verzonnen) installatiegegevens
BASSIN_CAP_M3 = 600.0
BASSIN_DIEPTE_CM = 300
SILO_CAP_M3 = 60.0
SILO_LAAG = 20.0
SILO_VOL = 80.0
POMP_HERSTART = 70.0  # aanname: pomp weer aan onder 70%
POMP_LITER_PER_UUR = 4000.0  # osmosewater dat de installatie levert
OSMOSE_RENDEMENT = 0.75  # deel van het bassinwater dat osmosewater wordt
BASSIN_DROOGLOOP = 5.0
DAK_M2 = 10000  # kasdek dat regen naar het bassin afvoert: 1 mm = 10 m3
# Weertype per dag: (neerslagkans per uur in %, neerslag in mm/uur als het regent)
WEERTYPES = {"droog": (5, 0.3), "buiig": (25, 1.5), "regenachtig": (60, 1.0)}

_lock = threading.RLock()
_berichten = deque(maxlen=50)
_gebeurtenissen = deque(maxlen=100)


def nu_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class Simulatie:
    def __init__(self):
        self.rng = random.Random()
        self.start_echt = time.monotonic()
        self.sim_tijd = datetime.now().replace(second=0, microsecond=0)
        self.gesimuleerd_min = 0
        self.bassin_m3 = 330.0
        self.bassin_min = 25.0  # instelbaar
        self.bassin_max = 90.0  # instelbaar
        self.silo_m3 = 36.0
        self.pomp_aan = True
        self.pomp_reden = "silo onder 70%, bijvullen"
        self.liter_vandaag = 0.0
        self.liter_totaal = 0.0
        self.regen_mm_per_uur = 0.0
        self.regen_m3_per_uur = 0.0
        self.bassin_overloop_m3 = 0.0
        self.vorige_meldingen = set()
        self.extern_gegeven_liter = 0.0
        self._dagtypes = {}  # datum -> weertype
        self._uurverwachting = {}  # heel uur -> (kans %, mm)
        self._regen_voor_dit_uur()

    # ---- fictief weerbericht ----
    def _dagtype(self, datum):
        if datum not in self._dagtypes:
            self._dagtypes[datum] = self.rng.choices(list(WEERTYPES), weights=[50, 35, 15])[0]
            for oud in [d for d in self._dagtypes if d < self.sim_tijd.date() - timedelta(days=1)]:
                del self._dagtypes[oud]
        return self._dagtypes[datum]

    def verwachting(self, uur_dt):
        """Neerslagkans (%) en verwachte neerslag (mm/uur) voor een heel uur."""
        sleutel = uur_dt.replace(minute=0, second=0, microsecond=0)
        if sleutel not in self._uurverwachting:
            kans, mm = WEERTYPES[self._dagtype(sleutel.date())]
            kans = max(0, min(95, round(kans + self.rng.uniform(-10, 10))))
            mm = round(mm * self.rng.uniform(0.6, 1.4), 1) if kans >= 10 else 0.0
            self._uurverwachting[sleutel] = (kans, mm)
            grens = self.sim_tijd - timedelta(hours=2)
            for oud in [k for k in self._uurverwachting if k < grens]:
                del self._uurverwachting[oud]
        return self._uurverwachting[sleutel]

    def _regen_voor_dit_uur(self):
        kans, mm = self.verwachting(self.sim_tijd)
        regende = self.regen_mm_per_uur > 0
        if mm > 0 and self.rng.random() < kans / 100:
            self.regen_mm_per_uur = round(mm * self.rng.uniform(0.6, 1.4), 1)
        else:
            self.regen_mm_per_uur = 0.0
        self.regen_m3_per_uur = round(self.regen_mm_per_uur * DAK_M2 / 1000, 1)
        if self.regen_mm_per_uur > 0 and not regende:
            self._log(f"Het begint te regenen ({self.regen_mm_per_uur} mm/uur = {self.regen_m3_per_uur} m3/uur naar het bassin)")
        elif regende and self.regen_mm_per_uur == 0:
            self._log("Het is gestopt met regenen")

    def weerbericht(self):
        start = self.sim_tijd.replace(minute=0)
        uren = []
        for i in range(1, 25):
            t = start + timedelta(hours=i)
            kans, mm = self.verwachting(t)
            uren.append({"tijd": t.isoformat(timespec="minutes"), "neerslagkans_procent": kans,
                         "verwachte_neerslag_mm": mm})
        dagen = []
        for i in range(3):
            d = self.sim_tijd.date() + timedelta(days=i)
            kans, mm = WEERTYPES[self._dagtype(d)]
            dagen.append({"datum": d.isoformat(), "verwachting": self._dagtype(d),
                          "neerslagkans_procent": kans,
                          "verwachte_neerslag_mm_dag": round(24 * kans / 100 * mm, 1),
                          "verwachte_instroom_bassin_m3": round(24 * kans / 100 * mm * DAK_M2 / 1000)})
        return {"bron": "fictief weerbericht (zelf gegenereerd)", "dakoppervlak_m2": DAK_M2,
                "uitleg": f"1 mm regen = {DAK_M2 / 1000:g} m3 naar het bassin",
                "komende_24_uur": uren, "komende_dagen": dagen}

    # ---- simulatie ----
    def bijwerken(self):
        doel = int((time.monotonic() - self.start_echt) * SIM_SNELHEID / 60)
        te_doen = doel - self.gesimuleerd_min
        if te_doen > MAX_INHAAL_MIN:
            self.gesimuleerd_min = doel - MAX_INHAAL_MIN
            te_doen = MAX_INHAAL_MIN
        for _ in range(max(0, te_doen) // STAP_MIN):
            self._stap(STAP_MIN)
            self.gesimuleerd_min += STAP_MIN

    def _log(self, tekst):
        _gebeurtenissen.append({"simulatie_tijd": self.sim_tijd.isoformat(timespec="minutes"), "tekst": tekst})

    def _stap(self, minuten):
        uur = minuten / 60
        vorige_dag = self.sim_tijd.date()
        self.sim_tijd += timedelta(minutes=minuten)
        if self.sim_tijd.date() != vorige_dag:
            self.liter_vandaag = 0.0

        # Regen volgt het (fictieve) weerbericht: elk heel uur opnieuw bepalen
        if self.sim_tijd.minute == 0:
            self._regen_voor_dit_uur()

        # Regen naar het bassin, met overloop
        self.bassin_m3 += self.regen_m3_per_uur * uur
        if self.bassin_m3 > BASSIN_CAP_M3:
            self.bassin_overloop_m3 += self.bassin_m3 - BASSIN_CAP_M3
            self.bassin_m3 = BASSIN_CAP_M3

        # Pompregeling osmose
        silo_pct = self.silo_m3 / SILO_CAP_M3 * 100
        bassin_pct = self.bassin_m3 / BASSIN_CAP_M3 * 100
        if self.pomp_aan:
            if silo_pct >= SILO_VOL:
                self._pomp(False, "silo vol (80%)")
            elif bassin_pct < BASSIN_DROOGLOOP:
                self._pomp(False, "bassin bijna leeg (droogloopbeveiliging)")
        else:
            if silo_pct < POMP_HERSTART and bassin_pct >= BASSIN_DROOGLOOP + 2:
                self._pomp(True, "silo onder 70%, bijvullen")

        if self.pomp_aan:
            liter = POMP_LITER_PER_UUR * uur
            self.bassin_m3 = max(0.0, self.bassin_m3 - liter / 1000 / OSMOSE_RENDEMENT)
            self.silo_m3 = min(SILO_CAP_M3, self.silo_m3 + liter / 1000)
            self.liter_vandaag += liter
            self.liter_totaal += liter

        # Gieten uit de silo: overdag meer
        overdag = 6 <= self.sim_tijd.hour < 20
        gieten = (2.6 if overdag else 0.4) * self.rng.uniform(0.8, 1.2)
        self.silo_m3 = max(0.0, self.silo_m3 - gieten * uur)
        self.gieten_m3_per_uur = round(gieten, 2)

        self.controleer_meldingen()

    def controleer_meldingen(self):
        """Nieuwe en opgeheven meldingen als gebeurtenis loggen."""
        nieuw = {m["code"] for m in self.meldingen()}
        for code in nieuw - self.vorige_meldingen:
            self._log(f"Melding: {code}")
        for code in self.vorige_meldingen - nieuw:
            self._log(f"Melding opgeheven: {code}")
        self.vorige_meldingen = nieuw

    def _pomp(self, aan, reden):
        self.pomp_aan = aan
        self.pomp_reden = reden
        self._log(f"Osmosepomp {'AAN' if aan else 'UIT'}: {reden}")

    # ---- weergave ----
    def bassin(self):
        pct = self.bassin_m3 / BASSIN_CAP_M3 * 100
        melding = "te laag" if pct < self.bassin_min else "te hoog" if pct > self.bassin_max else None
        return {
            "naam": "Regenwaterbassin",
            "capaciteit_m3": BASSIN_CAP_M3,
            "stand_m3": round(self.bassin_m3, 1),
            "stand_procent": round(pct, 1),
            "niveau_cm": round(pct / 100 * BASSIN_DIEPTE_CM),
            "grenzen": {"min_procent": self.bassin_min, "max_procent": self.bassin_max},
            "status": melding or "normaal",
            "melding": melding,
            "overloop_totaal_m3": round(self.bassin_overloop_m3, 1),
        }

    def silo(self):
        pct = self.silo_m3 / SILO_CAP_M3 * 100
        melding = "laag" if pct <= SILO_LAAG else "hoog" if pct >= SILO_VOL else None
        return {
            "naam": "Voorraadsilo osmosewater",
            "capaciteit_m3": SILO_CAP_M3,
            "stand_m3": round(self.silo_m3, 2),
            "stand_procent": round(pct, 1),
            "grenzen": {"laag_procent": SILO_LAAG, "vol_procent": SILO_VOL},
            "status": melding or "normaal",
            "melding": melding,
            "verbruik_gieten_m3_per_uur": getattr(self, "gieten_m3_per_uur", 0.0),
            "water_gegeven_door_groepen_liter": round(self.extern_gegeven_liter),
        }

    def osmose(self):
        return {
            "naam": "Osmose-installatie",
            "pomp_status": "aan" if self.pomp_aan else "uit",
            "reden": self.pomp_reden,
            "debiet_liter_per_uur": POMP_LITER_PER_UUR if self.pomp_aan else 0,
            "verwerkt_liter_vandaag": round(self.liter_vandaag),
            "verwerkt_liter_totaal": round(self.liter_totaal),
            "rendement_procent": round(OSMOSE_RENDEMENT * 100),
            "regeling": {"uit_bij_silo_procent": SILO_VOL, "aan_onder_silo_procent": POMP_HERSTART},
        }

    def weer(self):
        kans, mm = self.verwachting(self.sim_tijd + timedelta(hours=1))
        return {
            "regent": self.regen_mm_per_uur > 0,
            "neerslag_mm_per_uur": self.regen_mm_per_uur,
            "regen_naar_bassin_m3_per_uur": self.regen_m3_per_uur,
            "verwachting_vandaag": self._dagtype(self.sim_tijd.date()),
            "volgend_uur": {"neerslagkans_procent": kans, "verwachte_neerslag_mm": mm},
            "bron": "fictief weerbericht, zie /weerbericht",
        }

    def meldingen(self):
        uit = []
        b = self.bassin_m3 / BASSIN_CAP_M3 * 100
        s = self.silo_m3 / SILO_CAP_M3 * 100
        if b < self.bassin_min:
            uit.append({"code": "bassin_te_laag", "tekst": f"Bassin onder {self.bassin_min}%"})
        if b > self.bassin_max:
            uit.append({"code": "bassin_te_hoog", "tekst": f"Bassin boven {self.bassin_max}%"})
        if s <= SILO_LAAG:
            uit.append({"code": "silo_laag", "tekst": f"Silo op of onder {SILO_LAAG}%"})
        if s >= SILO_VOL:
            uit.append({"code": "silo_hoog", "tekst": f"Silo op of boven {SILO_VOL}% (vol)"})
        return uit

    def alles(self):
        return {
            "groep": GROEP,
            "bedrijf": BEDRIJF,
            "nepdata": True,
            "tijdstip": nu_iso(),
            "simulatie_tijd": self.sim_tijd.isoformat(timespec="minutes"),
            **self.meting(),
            "weer": self.weer(),
            "bassin": self.bassin(),
            "silo": self.silo(),
            "osmose": self.osmose(),
            "meldingen": self.meldingen(),
        }


    # ---- metingen: elke MEET_INTERVAL seconden een nieuwe meting ----
    def nieuwe_meting(self):
        self.bijwerken()
        self.meting_nr = getattr(self, "meting_nr", 0) + 1
        self.meetmoment = nu_iso()
        self.meet_mono = time.monotonic()

    def meting(self):
        over = MEET_INTERVAL - (time.monotonic() - getattr(self, "meet_mono", time.monotonic()))
        return {
            "meting_nr": getattr(self, "meting_nr", 0),
            "meetmoment": getattr(self, "meetmoment", None),
            "interval_seconden": MEET_INTERVAL,
            "volgende_meting_over_seconden": max(0, round(over, 1)),
        }


SIM = Simulatie()


def meetlus():
    """Achtergrondthread: precies elke MEET_INTERVAL seconden een nieuwe (fictieve) meting."""
    volgende = time.monotonic()
    while True:
        with _lock:
            SIM.nieuwe_meting()
        volgende += MEET_INTERVAL
        time.sleep(max(0.0, volgende - time.monotonic()))


def schoon(waarde, maxlen):
    if not isinstance(waarde, str):
        waarde = "" if waarde is None else str(waarde)
    return "".join(c for c in waarde if c.isprintable()).strip()[:maxlen]


def maak_antwoord(van):
    b, s, o = SIM.bassin(), SIM.silo(), SIM.osmose()
    meld = ", ".join(m["tekst"] for m in SIM.meldingen()) or "geen meldingen"
    return (
        f"Bedankt{(' ' + van) if van else ''}, je bericht is ontvangen. "
        f"Bassin {b['stand_procent']}%, silo {s['stand_procent']}% ({s['stand_m3']} m3), "
        f"osmosepomp {o['pomp_status']}. Meldingen: {meld}. "
        "Opdrachten in berichten worden niet uitgevoerd."
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "Watervoorraad/" + VERSIE
    sys_version = ""

    def _stuur(self, code, body):
        raw = json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _lees_json(self):
        try:
            lengte = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            lengte = 0
        if lengte <= 0 or lengte > MAX_BERICHT_BYTES:
            raise ValueError(f"stuur JSON van 1 tot {MAX_BERICHT_BYTES} bytes")
        try:
            inhoud = json.loads(self.rfile.read(lengte).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ValueError("geen geldige JSON")
        if not isinstance(inhoud, dict):
            raise ValueError("verwacht een JSON-object")
        return inhoud

    def do_OPTIONS(self):
        self._stuur(200, {})

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        pad = urlparse(self.path).path.rstrip("/") or "/"
        with _lock:
            if pad == "/":
                body = {
                    "groep": GROEP,
                    "omschrijving": "Gesimuleerde watervoorraad van een fictief tuinbouwbedrijf (nepdata)",
                    "simulatie_snelheid": f"1 echte minuut = {SIM_SNELHEID:g} simulatieminuten",
                    "nieuwe_meting": f"elke {MEET_INTERVAL} seconden",
                    "endpoints": {
                        "GET /data": "alles: weer, bassin, silo, osmose, meldingen",
                        "GET /bassin": "watermeter regenwaterbassin + instelbare grenzen",
                        "GET /silo": "voorraadsilo osmosewater (m3 en %)",
                        "GET /osmose": "pompstatus en verwerkte liters",
                        "GET /weerbericht": "fictief weerbericht: regen nu, komende 24 uur en 3 dagen",
                        "GET /meldingen":"actieve meldingen + laatste gebeurtenissen",
                        "GET /status": "korte samenvatting",
                        "GET /instellingen": "huidige grenzen bassin",
                        "POST /instellingen": 'JSON {"bassin_min_procent": 25, "bassin_max_procent": 90}',
                        "POST /water-geven": 'JSON {"van": "groep ...", "liter": 2000}; haalt water uit de silo (max 10000 liter per keer)',
                        "POST /bericht": 'JSON {"van": "...", "tekst": "..."}; je krijgt een antwoord terug',
                        "GET /berichten": "laatst ontvangen berichten (alleen in geheugen)",
                    },
                }
            elif pad == "/data":
                body = SIM.alles()
            elif pad == "/bassin":
                body = {"groep": GROEP, "simulatie_tijd": SIM.alles()["simulatie_tijd"], **SIM.bassin()}
            elif pad == "/silo":
                body = {"groep": GROEP, "simulatie_tijd": SIM.alles()["simulatie_tijd"], **SIM.silo()}
            elif pad == "/osmose":
                body = {"groep": GROEP, "simulatie_tijd": SIM.alles()["simulatie_tijd"], **SIM.osmose()}
            elif pad == "/weerbericht":
                body = {"groep": GROEP, "simulatie_tijd": SIM.sim_tijd.isoformat(timespec="minutes"),
                        "nu": SIM.weer(), **SIM.weerbericht()}
            elif pad == "/meldingen":
                body = {"groep": GROEP, "meldingen": SIM.meldingen(),
                        "gebeurtenissen": list(_gebeurtenissen)[-20:][::-1]}
            elif pad == "/status":
                b, s, o = SIM.bassin(), SIM.silo(), SIM.osmose()
                body = {"groep": GROEP, "online": True, "tijdstip": nu_iso(),
                        "regent": SIM.weer()["regent"],
                        "bassin_procent": b["stand_procent"], "silo_procent": s["stand_procent"],
                        "silo_m3": s["stand_m3"], "osmosepomp": o["pomp_status"],
                        "aantal_meldingen": len(SIM.meldingen())}
            elif pad == "/instellingen":
                body = {"groep": GROEP, "bassin_min_procent": SIM.bassin_min,
                        "bassin_max_procent": SIM.bassin_max}
            elif pad == "/berichten":
                body = {"groep": GROEP, "aantal": len(_berichten), "berichten": list(_berichten)}
            else:
                return self._stuur(404, {"fout": "onbekend adres", "zie": "/"})
            if pad in ("/bassin", "/silo", "/osmose", "/weerbericht", "/meldingen", "/status"):
                body = {**body, **SIM.meting()}
        self._stuur(200, body)

    def do_POST(self):
        pad = urlparse(self.path).path.rstrip("/")
        if pad not in ("/bericht", "/instellingen", "/water-geven"):
            return self._stuur(404, {"fout": "onbekend adres", "zie": "/"})
        try:
            inhoud = self._lees_json()
        except ValueError as e:
            return self._stuur(400, {"fout": str(e)})

        with _lock:
            if pad == "/water-geven":
                liter = inhoud.get("liter")
                if liter is None and isinstance(inhoud.get("m3"), (int, float)):
                    liter = inhoud["m3"] * 1000
                if not isinstance(liter, (int, float)) or isinstance(liter, bool) or not 0 < liter <= MAX_GEVEN_LITER:
                    return self._stuur(400, {"fout": f'stuur {{"liter": getal}} tussen 1 en {MAX_GEVEN_LITER:g}'})
                van = schoon(inhoud.get("van") or inhoud.get("groep"), 60) or "onbekende groep"
                gegeven = min(float(liter), SIM.silo_m3 * 1000)
                SIM.silo_m3 = max(0.0, SIM.silo_m3 - gegeven / 1000)
                SIM.extern_gegeven_liter += gegeven
                SIM._log(f"{van} gaf {gegeven:.0f} liter water uit de silo")
                SIM.controleer_meldingen()
                silo = SIM.silo()
                return self._stuur(200, {
                    "groep": GROEP, "gegeven_liter": round(gegeven),
                    "gevraagd_liter": round(float(liter)),
                    "volledig": gegeven >= float(liter),
                    "silo": silo, "meldingen": SIM.meldingen(),
                })
            if pad == "/instellingen":
                nieuw_min = inhoud.get("bassin_min_procent", SIM.bassin_min)
                nieuw_max = inhoud.get("bassin_max_procent", SIM.bassin_max)
                ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100
                         for v in (nieuw_min, nieuw_max))
                if not ok or nieuw_min >= nieuw_max:
                    return self._stuur(400, {"fout": "grenzen moeten getallen 0-100 zijn en min < max"})
                SIM.bassin_min, SIM.bassin_max = float(nieuw_min), float(nieuw_max)
                SIM._log(f"Grenzen bassin ingesteld op {SIM.bassin_min:g}% - {SIM.bassin_max:g}%")
                return self._stuur(200, {"groep": GROEP, "opgeslagen": True,
                                         "bassin_min_procent": SIM.bassin_min,
                                         "bassin_max_procent": SIM.bassin_max,
                                         "bassin": SIM.bassin()})

            bericht = {
                "van": schoon(inhoud.get("van") or inhoud.get("groep"), 60),
                "tekst": schoon(inhoud.get("tekst") or inhoud.get("bericht"), MAX_TEKST),
                "ontvangen_op": nu_iso(),
            }
            if not bericht["tekst"]:
                return self._stuur(400, {"fout": 'veld "tekst" ontbreekt of is leeg'})
            _berichten.append(bericht)
            antwoord = maak_antwoord(bericht["van"])
        self._stuur(200, {"groep": GROEP, "ontvangen": True,
                          "ontvangen_op": bericht["ontvangen_op"], "antwoord": antwoord})

    def log_message(self, fmt, *args):
        print(f"{self.log_date_time_string()} {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}")


if __name__ == "__main__":
    poort = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
    print(f"Watervoorraad-dienst draait op http://{host}:{poort}")
    threading.Thread(target=meetlus, daemon=True).start()
    ThreadingHTTPServer((host, poort), Handler).serve_forever()
