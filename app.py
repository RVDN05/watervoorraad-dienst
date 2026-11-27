"""Watervoorraad-dienst: kleine webdienst met een gesimuleerd (nep)tuinbouwbedrijf.

Situatie (alles verzonnen):
- Regenwaterbassin met watermeter. Melding bij te hoog/te laag; die grenzen zijn instelbaar.
  Onder 15% vult de suppletie (leidingwater) het bassin bij tot 30%.
- Voorraadsilo met osmosewater: stand in m3 en %. Laag = 20%, vol/hoog = 80%.
- Osmose-installatie: pompt water uit het bassin, zuivert het en vult de silo.
  Pomp UIT bij een volle silo (80%), weer AAN onder 70% (aanname); droogloopbeveiliging
  onder 5% bassin; bij dure stroom wacht de pomp zolang de silo boven 50% zit.
- De kas giet uit de silo; een nevelinstallatie gebruikt ook osmosewater.
- Kasdek 10.000 m2: 1 mm regen = 10 m3 naar het bassin.

Koppelingen met de andere groepen (alleen getallen worden overgenomen, met een eigen
reserve als een dienst niet bereikbaar is):
- WEER_URL       (Weertomaat)      neerslag per uur  -> regen in het bassin; weerwaarschuwingen -> meldingen
- ENERGIE_URL    (groep 4 Energie)  stroomprijs        -> osmosepomp wacht bij dure stroom
- PLAAG_URL      (groep 5 Plaag)    RV + risicoscore   -> nevelinstallatie bij droge lucht + plaagrisico
- WATERGIFT_URL  (Kasdata watergift) gift per m2/dag    -> zoveel water gaat uit de silo
Een lege variabele zet de koppeling uit. Zie GET /koppelingen.

Elke 5 seconden een nieuwe meting (achtergrondthread); 1 echte minuut = 1 simulatie-uur.

Cursusregels: alleen nepdata, leest geen bestanden, geen geheimen,
berichten worden alleen gelezen en beantwoord, nooit uitgevoerd.

Starten:  python app.py   (poort 8000, of de PORT-variabele van Render)
"""

import json
import os
import re
import random
import threading
import time
import urllib.request
from collections import deque
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from dashboard import DASHBOARD_HTML

try:
    from zoneinfo import ZoneInfo
    NL = ZoneInfo("Europe/Amsterdam")
except Exception:  # bv. Windows zonder tzdata: dan de lokale tijd
    NL = None

GROEP = "watervoorraad"
BEDRIJF = "Tuinbouwbedrijf (fictief)"
VERSIE = "3.0"
SIM_SNELHEID = float(os.environ.get("SIM_SNELHEID", "60"))  # simulatieseconden per echte seconde
STAP_MIN = 1
MAX_INHAAL_MIN = 2 * 24 * 60
MEET_INTERVAL = 5  # elke 5 echte seconden een nieuwe meting (= 5 simulatieminuten)

MAX_BERICHT_BYTES = 4096
MAX_TEKST = 500
MAX_GEVEN_LITER = 10000

# Vaste (verzonnen) installatiegegevens
BASSIN_CAP_M3 = 1500.0
BASSIN_DIEPTE_CM = 300
SILO_CAP_M3 = 60.0
SILO_LAAG = 20.0
SILO_VOL = 80.0
POMP_HERSTART = 70.0
POMP_LITER_PER_UUR = 4000.0
OSMOSE_RENDEMENT = 0.75
OSMOSE_KWH_PER_M3 = 1.5  # stroom per m3 osmosewater -> 6 kW bij 4000 l/uur
BASSIN_DROOGLOOP = 5.0
SUPPLETIE_AAN = 15.0
SUPPLETIE_UIT = 30.0
SUPPLETIE_M3_PER_UUR = 8.0
DAK_M2 = 10000
KAS_M2 = 10000  # 4 afdelingen van 2500 m2
NEVEL_LITER_PER_UUR = 300.0
NEVEL_RV_GRENS = 65.0
NEVEL_RISICO_GRENS = 50.0
STROOM_DUUR_EUR_MWH = float(os.environ.get("STROOM_DUUR_EUR_MWH", "120"))
STROOM_SILO_MIN = 50.0
STROOM_RESERVE_EUR_MWH = 100.0
WEERTYPES = {"droog": (5, 0.3), "buiig": (25, 1.5), "regenachtig": (60, 1.0)}

KOPPEL_URLS = {
    "weer": os.environ.get("WEER_URL", "https://weertomaat.weertomaat.workers.dev"),
    "energie": os.environ.get("ENERGIE_URL", "https://sized-pension-pointed-scheme.trycloudflare.com"),
    "plaag": os.environ.get("PLAAG_URL", "https://plaagdetectie-groep5.onrender.com"),
    "watergift": os.environ.get("WATERGIFT_URL", "https://conscious-loops-methods-passes.trycloudflare.com"),
    "groep6": os.environ.get("GROEP6_URL", "https://hilly.pythonanywhere.com"),
    "klimaat": os.environ.get("KLIMAAT_URL", "https://miscellaneous-apnic-plugin-rugs.trycloudflare.com"),
}
KOPPEL_INFO = {
    "weer": ("Weertomaat", "neerslag per uur -> regen in het bassin; waarschuwingen (vorst, regen, storm, hitte)"),
    "energie": ("Groep 4 - Energie", "stroomprijs -> osmosepomp wacht bij dure stroom"),
    "plaag": ("Groep 5 - Plaagdetectie", "RV en risicoscore -> nevelinstallatie"),
    "watergift": ("Kasdata watergift", "gift per m2 per dag -> water uit de silo"),
    "groep6": ("Groep 6 - Waterdienst", "bassin en silo van groep 6, ter vergelijking in /data en /groep6"),
    "klimaat": ("Dienst 2 - Klimaatsensoren", "kas-RV per uur -> nevelinstallatie; kasklimaat in /data"),
}
KOPPEL_INTERVAL = {"energie": 30, "plaag": 30, "watergift": 120, "groep6": 15, "klimaat": 300}  # seconden
KOPPEL_TIMEOUT = 8
KOPPEL_MAX_BYTES = 1_000_000
KOPPEL_GELDIG = {"energie": 180, "plaag": 180, "watergift": 900, "groep6": 120, "klimaat": 3600}  # daarna reserve
G6_STATUS = {"laag", "normaal", "hoog", "vol", "te laag", "te hoog", "kritiek", "leeg"}
NAAM_RE = re.compile(r"^[a-z_]{1,30}$")  # alleen eenvoudige namen (bv. witte_vlieg) uit andere diensten
WEER_WAARSCHUWINGEN = {
    "vorst": "let op bevriezing van leidingen en bassin",
    "regen": "veel regen: het bassin kan snel stijgen of overlopen",
    "storm": "storm: controleer kasdek en goten (regenafvoer naar het bassin)",
    "hitte": "hitte: hogere watervraag, houd de silo goed gevuld",
}
WEER_VERVERS_S = 600
G6_POMP = {"aan", "uit", "storing"}

_lock = threading.RLock()
_berichten = deque(maxlen=50)
_gebeurtenissen = deque(maxlen=100)
_historie = deque(maxlen=288)  # 24 simulatie-uren bij 5 minuten per meting
_uurhistorie = deque(maxlen=24 * 14)  # 14 simulatiedagen, 1 punt per uur
_daghistorie = deque(maxlen=30)  # samenvatting per simulatiedag
VOORSIM_DAGEN = int(os.environ.get("VOORSIM_DAGEN", "7"))


def nu_dt():
    return datetime.now(NL) if NL else datetime.now(timezone.utc).astimezone()


def nu_iso():
    return nu_dt().isoformat(timespec="seconds")


# ---------------------------------------------------------------- koppelingen
def getal(waarde, laag, hoog):
    """Alleen echte getallen binnen een redelijk bereik worden overgenomen."""
    if isinstance(waarde, bool) or not isinstance(waarde, (int, float)):
        return None
    return float(waarde) if laag <= waarde <= hoog else None


def haal_json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "watervoorraad-dienst (cursusproject)", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=KOPPEL_TIMEOUT) as r:
        ruw = r.read(KOPPEL_MAX_BYTES + 1)
    if len(ruw) > KOPPEL_MAX_BYTES:
        raise ValueError("antwoord te groot")
    return json.loads(ruw.decode("utf-8-sig"))


class Koppelingen:
    def __init__(self):
        self.staat = {
            naam: {"url": url.rstrip("/"), "aan": bool(url), "laatste_poging": None, "laatste_succes": None,
                   "succes_mono": None, "fout": None, "pogingen": 0, "gelukt": 0, "waarden": {}}
            for naam, url in KOPPEL_URLS.items()
        }
        self.volgende = {naam: 0.0 for naam in KOPPEL_URLS}
        self.weer_dagen = {}  # weerdatum -> {"uren": {uur: (kans, mm)}, "waarschuwingen": {soort: niveau}, "opgehaald": t}
        self.weer_poging = {}  # weerdatum -> monotonic laatste poging

    def _registreer(self, naam, ok, fout=None, waarden=None):
        s = self.staat[naam]
        s["laatste_poging"] = nu_iso()
        s["pogingen"] += 1
        if ok:
            s["gelukt"] += 1
            s["laatste_succes"] = s["laatste_poging"]
            s["succes_mono"] = time.monotonic()
            s["fout"] = None
            if waarden is not None:
                s["waarden"] = waarden
        else:
            s["fout"] = fout

    def vers(self, naam):
        s = self.staat[naam]
        if not s["aan"] or s["succes_mono"] is None:
            return False
        return time.monotonic() - s["succes_mono"] < KOPPEL_GELDIG.get(naam, 10 ** 9)

    def waarde(self, naam, sleutel):
        return self.staat[naam]["waarden"].get(sleutel) if self.vers(naam) else None

    # -- weer: per (gespiegelde) datum de uurwaarden ophalen
    @staticmethod
    def weer_datum(d):
        """Weertomaat heeft data van 1 jan 2026 t/m een week vooruit; daarbuiten draaien we rond."""
        start = date(2026, 1, 1)
        eind = nu_dt().date() + timedelta(days=7)
        if start <= d <= eind:
            return d
        return start + timedelta(days=(d - start).days % ((eind - start).days + 1))

    def weer_uur(self, sim_dt):
        dag = self.weer_dagen.get(self.weer_datum(sim_dt.date()))
        return dag["uren"].get(sim_dt.hour) if dag else None

    def vorst(self, sim_d):
        return self.waarschuwingen(sim_d).get("vorst")

    def waarschuwingen(self, sim_d):
        """Weerwaarschuwingen van Weertomaat voor die dag: {soort: niveau}."""
        dag = self.weer_dagen.get(self.weer_datum(sim_d))
        return dict(dag["waarschuwingen"]) if dag else {}

    def _haal_weerdag(self, wd):
        self.weer_poging[wd] = time.monotonic()
        try:
            d = haal_json(f"{self.staat['weer']['url']}/api/weer/dag?datum={wd.isoformat()}")
            uren = {}
            for u in d.get("uren", []) if isinstance(d, dict) else []:
                if not isinstance(u, dict) or not isinstance(u.get("tijd"), str):
                    continue
                try:
                    uur = int(u["tijd"][11:13])
                except ValueError:
                    continue
                mm = getal(u.get("neerslag"), 0, 50)
                kans = getal(u.get("neerslagkans"), 0, 100)
                if mm is not None and 0 <= uur <= 23:
                    uren[uur] = (round(kans) if kans is not None else (100 if mm > 0 else 0), round(mm, 1))
            if len(uren) < 12:
                raise ValueError("te weinig uurwaarden")
            waarsch = {}
            rang = {"geel": 1, "oranje": 2, "rood": 3}
            for w in d.get("waarschuwingen", []) or []:
                if isinstance(w, dict) and w.get("soort") in WEER_WAARSCHUWINGEN and w.get("niveau") in rang:
                    oud = waarsch.get(w["soort"])
                    if oud is None or rang[w["niveau"]] > rang[oud]:
                        waarsch[w["soort"]] = w["niveau"]
            vorst = waarsch.get("vorst")
            with _lock:
                self.weer_dagen[wd] = {"uren": uren, "waarschuwingen": waarsch, "opgehaald": time.monotonic()}
                for oud in sorted(self.weer_dagen)[:-12]:
                    del self.weer_dagen[oud]
                self._registreer("weer", True, waarden={
                    "laatste_datum": wd.isoformat(), "neerslag_dag_mm": round(sum(m for _, m in uren.values()), 1),
                    "vorstwaarschuwing": vorst, "waarschuwingen": waarsch})
        except Exception as e:
            with _lock:
                self._registreer("weer", False, type(e).__name__)

    def _haal_energie(self):
        try:
            d = haal_json(f"{self.staat['energie']['url']}/api/stroomprijs")
            prijs = getal(d.get("prijs_eur_mwh") if isinstance(d, dict) else None, -1000, 5000)
            if prijs is None and isinstance(d, dict) and isinstance(d.get("stroom"), dict):
                prijs = getal(d["stroom"].get("prijs_eur_mwh"), -1000, 5000)
            if prijs is None:
                raise ValueError("geen stroomprijs")
            with _lock:
                self._registreer("energie", True, waarden={"stroomprijs_eur_mwh": prijs})
        except Exception as e:
            with _lock:
                self._registreer("energie", False, type(e).__name__)

    def _haal_plaag(self):
        try:
            d = haal_json(f"{self.staat['plaag']['url']}/data")
            if not isinstance(d, dict):
                raise ValueError("geen object")
            weer = d.get("weer") if isinstance(d.get("weer"), dict) else {}
            rv = getal(weer.get("rv_procent"), 0, 100)
            risico = getal(d.get("risicoscore"), 0, 100)
            if rv is None or risico is None:
                raise ValueError("geen RV of risicoscore")
            ruw_alarm = d.get("alarm")
            alarm = bool(ruw_alarm)  # null/false = geen alarm; een object of true = alarm
            alarm_plaag = None
            if isinstance(ruw_alarm, dict) and isinstance(ruw_alarm.get("plaag"), str) and NAAM_RE.match(ruw_alarm["plaag"]):
                alarm_plaag = ruw_alarm["plaag"]
            vangsten = {}
            v = d.get("vangsten_per_vangplaat")
            if isinstance(v, dict):
                for naam, aantal in list(v.items())[:12]:
                    a = getal(aantal, 0, 100000)
                    if isinstance(naam, str) and NAAM_RE.match(naam) and a is not None:
                        vangsten[naam] = a
            with _lock:
                self._registreer("plaag", True, waarden={
                    "rv_procent": rv, "risicoscore": risico, "alarm": alarm, "alarm_plaag": alarm_plaag,
                    "vangsten_per_vangplaat": vangsten,
                    "kastemperatuur_c": getal(weer.get("temperatuur_c"), -20, 60)})
        except Exception as e:
            with _lock:
                self._registreer("plaag", False, type(e).__name__)

    def _haal_watergift(self):
        try:
            d = haal_json(f"{self.staat['watergift']['url']}/api/dagoverzicht?dagen=3")
            rijen = d.get("rijen", []) if isinstance(d, dict) else []
            per_dag = {}
            for r in rijen:
                if not isinstance(r, dict) or not isinstance(r.get("datum"), str):
                    continue
                g = getal(r.get("gift_L_m2"), 0, 20)
                if g is not None:
                    per_dag.setdefault(r["datum"][:10], []).append(g)
            if not per_dag:
                raise ValueError("geen giftdata")
            datums = sorted(per_dag)
            # laatste volledige dag (gisteren); is er maar een dag, dan die
            dag = datums[-2] if len(datums) >= 2 else datums[-1]
            gem = sum(per_dag[dag]) / len(per_dag[dag])
            with _lock:
                self._registreer("watergift", True, waarden={
                    "datum": dag, "afdelingen": len(per_dag[dag]), "gift_L_m2_dag": round(gem, 2),
                    "gift_m3_dag": round(gem * KAS_M2 / 1000, 1)})
        except Exception as e:
            with _lock:
                self._registreer("watergift", False, type(e).__name__)

    def _haal_groep6(self):
        try:
            d = haal_json(f"{self.staat['groep6']['url']}/status")
            b = d.get("bassin") if isinstance(d, dict) and isinstance(d.get("bassin"), dict) else None
            s = d.get("silo") if isinstance(d, dict) and isinstance(d.get("silo"), dict) else None
            if b is None or s is None:
                raise ValueError("geen bassin/silo")
            bp = getal(b.get("procent"), 0, 100)
            sp = getal(s.get("procent"), 0, 100)
            if bp is None or sp is None:
                raise ValueError("geen procenten")
            status = b.get("status") if b.get("status") in G6_STATUS else None
            pomp = s.get("pomp") if s.get("pomp") in G6_POMP else None
            with _lock:
                self._registreer("groep6", True, waarden={
                    "bassin_procent": bp,
                    "bassin_inhoud_m3": getal(b.get("inhoud_m3"), 0, 1e6),
                    "bassin_capaciteit_m3": getal(b.get("max_inhoud_m3"), 0, 1e6),
                    "bassin_peil_cm": getal(b.get("peil_cm"), 0, 10000),
                    "bassin_status": status,
                    "laatste_neerslag_mm": getal(b.get("laatste_neerslag_mm"), 0, 500),
                    "silo_procent": sp,
                    "silo_inhoud_m3": getal(s.get("inhoud_m3"), 0, 1e6),
                    "silo_capaciteit_m3": getal(s.get("capaciteit_m3"), 0, 1e6),
                    "silo_pomp": pomp,
                })
        except Exception as e:
            with _lock:
                self._registreer("groep6", False, type(e).__name__)

    def _haal_klimaat(self):
        try:
            d = haal_json(self.staat["klimaat"]["url"] + "/")
            uren = {}
            for u in d.get("uurwaarden", []) if isinstance(d, dict) else []:
                if not isinstance(u, dict) or not isinstance(u.get("tijd"), str) or len(u["tijd"]) < 13:
                    continue
                try:
                    uur = int(u["tijd"][11:13])
                except ValueError:
                    continue
                rv = getal(u.get("rv"), 0, 100)
                if rv is None or not 0 <= uur <= 23:
                    continue
                uren[uur] = {"rv_procent": rv,
                             "kastemperatuur_c": getal(u.get("kastemperatuur"), -20, 60),
                             "co2_ppm": getal(u.get("co2"), 0, 5000),
                             "bladtemperatuur_c": getal(u.get("bladtemperatuur"), -20, 60)}
            if len(uren) < 12:
                raise ValueError("te weinig uurwaarden")
            with _lock:
                self._registreer("klimaat", True, waarden={"uren": uren})
        except Exception as e:
            with _lock:
                self._registreer("klimaat", False, type(e).__name__)

    def kasklimaat(self, sim_dt):
        """Klimaatwaarden voor het simulatie-uur (dagprofiel van dienst 2), of None."""
        uren = self.waarde("klimaat", "uren")
        return uren.get(sim_dt.hour) if uren else None

    def groep6(self):
        if not self.vers("groep6"):
            return None
        return {"dienst": "Groep 6 - Waterdienst", "url": self.staat["groep6"]["url"],
                "opgehaald": self.staat["groep6"]["laatste_succes"], **self.staat["groep6"]["waarden"]}

    def lus(self, sim):
        """Achtergrondthread: haalt de data van de andere groepen op (nooit onder het slot)."""
        while True:
            nu = time.monotonic()
            if self.staat["weer"]["aan"]:
                with _lock:
                    sd = sim.sim_tijd
                echt_vandaag = nu_dt().date()
                for i in range(3):  # vandaag + 2 dagen vooruit (simulatie)
                    wd = self.weer_datum(sd.date() + timedelta(days=i))
                    dag = self.weer_dagen.get(wd)
                    # verwachtingen en 'vandaag' veranderen: die elke 10 minuten opnieuw ophalen
                    verouderd = dag is not None and wd >= echt_vandaag and nu - dag.get("opgehaald", 0) > WEER_VERVERS_S
                    if (dag is None or verouderd) and nu - self.weer_poging.get(wd, -1e9) > 60:
                        self._haal_weerdag(wd)
            for naam, functie in (("energie", self._haal_energie), ("plaag", self._haal_plaag),
                                  ("watergift", self._haal_watergift), ("groep6", self._haal_groep6),
                                  ("klimaat", self._haal_klimaat)):
                if self.staat[naam]["aan"] and nu >= self.volgende[naam]:
                    self.volgende[naam] = nu + KOPPEL_INTERVAL[naam]
                    functie()
            time.sleep(2)

    def voor_start(self, vandaag, dagen):
        """Eenmalig voor de voorsimulatie: actuele waarden + het weer van de afgelopen dagen ophalen."""
        for naam, functie in (("energie", self._haal_energie), ("plaag", self._haal_plaag),
                              ("watergift", self._haal_watergift), ("groep6", self._haal_groep6),
                              ("klimaat", self._haal_klimaat)):
            if self.staat[naam]["aan"]:
                functie()
                self.volgende[naam] = time.monotonic() + KOPPEL_INTERVAL[naam]
        if self.staat["weer"]["aan"]:
            for i in range(dagen, -2, -1):
                self._haal_weerdag(self.weer_datum(vandaag - timedelta(days=i)))
                if self.staat["weer"]["gelukt"] == 0:
                    break  # Weertomaat onbereikbaar: eigen weerbericht gebruiken

    def overzicht(self):
        uit = {}
        for naam, s in self.staat.items():
            titel, gebruik = KOPPEL_INFO[naam]
            if naam == "weer":
                vers = bool(self.weer_dagen) and s["fout"] is None
            else:
                vers = self.vers(naam)
            uit[naam] = {
                "dienst": titel,
                "url": s["url"] or None,
                "gebruik": gebruik,
                "aan": s["aan"],
                "status": "uit" if not s["aan"] else ("ok" if vers else ("fout" if s["pogingen"] else "wacht")),
                "bron_nu": "extern" if vers else "eigen reserve",
                "laatste_poging": s["laatste_poging"],
                "laatste_succes": s["laatste_succes"],
                "fout": s["fout"],
                "pogingen": s["pogingen"],
                "gelukt": s["gelukt"],
                "waarden": ({"uurwaarden": len(s["waarden"].get("uren", {}))} if naam == "klimaat" else s["waarden"]),
            }
        return uit


KOP = Koppelingen()


# ---------------------------------------------------------------- simulatie
class Simulatie:
    def __init__(self):
        self.rng = random.Random()
        self.start_echt = time.monotonic()
        self.sim_tijd = nu_dt().replace(second=0, microsecond=0, tzinfo=None)
        self.gesimuleerd_min = 0
        self.bassin_m3 = 1050.0
        self.bassin_min = 25.0
        self.bassin_max = 90.0
        self.silo_m3 = 36.0
        self.pomp_aan = True
        self.pomp_reden = "silo onder 70%, bijvullen"
        self.pomp_noodvul = False
        self.liter_vandaag = 0.0
        self.liter_totaal = 0.0
        self.kwh_vandaag = 0.0
        self.kosten_vandaag = 0.0
        self.regen_mm_per_uur = 0.0
        self.regen_m3_per_uur = 0.0
        self.regen_bron = "eigen weerbericht"
        self.bassin_overloop_m3 = 0.0
        self.suppletie_aan = False
        self.suppletie_vandaag = 0.0
        self.suppletie_totaal = 0.0
        self.nevel_aan = False
        self.nevel_reden = "geen plaagdata"
        self.nevel_liter_vandaag = 0.0
        self.gieten_m3_per_uur = 0.0
        self.gieten_bron = "eigen gietmodel"
        self.gift_vandaag_m3 = 0.0
        self.vorige_meldingen = set()
        self.extern_gegeven_liter = 0.0
        self.regen_mm_vandaag = 0.0
        self.extremen = None
        self.meting_nr = 0
        self.meetmoment = None
        self.meet_mono = time.monotonic()
        self._dagtypes = {}
        self._uurverwachting = {}
        self._regen_voor_dit_uur()

    # ---- weer (extern via Weertomaat, anders eigen fictief weerbericht) ----
    def _dagtype(self, datum):
        if datum not in self._dagtypes:
            self._dagtypes[datum] = self.rng.choices(list(WEERTYPES), weights=[50, 35, 15])[0]
            for oud in [d for d in self._dagtypes if d < self.sim_tijd.date() - timedelta(days=1)]:
                del self._dagtypes[oud]
        return self._dagtypes[datum]

    def verwachting(self, uur_dt):
        """(neerslagkans %, neerslag mm/uur, bron) voor een heel uur."""
        extern = KOP.weer_uur(uur_dt)
        if extern is not None:
            return extern[0], extern[1], "Weertomaat"
        sleutel = uur_dt.replace(minute=0, second=0, microsecond=0)
        if sleutel not in self._uurverwachting:
            kans, mm = WEERTYPES[self._dagtype(sleutel.date())]
            kans = max(0, min(95, round(kans + self.rng.uniform(-10, 10))))
            mm = round(mm * self.rng.uniform(0.6, 1.4), 1) if kans >= 10 else 0.0
            self._uurverwachting[sleutel] = (kans, mm)
            grens = self.sim_tijd - timedelta(hours=2)
            for oud in [k for k in self._uurverwachting if k < grens]:
                del self._uurverwachting[oud]
        kans, mm = self._uurverwachting[sleutel]
        return kans, mm, "eigen weerbericht"

    def _regen_voor_dit_uur(self):
        kans, mm, bron = self.verwachting(self.sim_tijd)
        regende = self.regen_mm_per_uur > 0
        if bron == "Weertomaat":
            self.regen_mm_per_uur = mm  # gemeten/verwachte neerslag van dat uur
        elif mm > 0 and self.rng.random() < kans / 100:
            self.regen_mm_per_uur = round(mm * self.rng.uniform(0.6, 1.4), 1)
        else:
            self.regen_mm_per_uur = 0.0
        self.regen_bron = bron
        self.regen_m3_per_uur = round(self.regen_mm_per_uur * DAK_M2 / 1000, 1)
        if self.regen_mm_per_uur > 0 and not regende:
            self._log(f"Het begint te regenen ({self.regen_mm_per_uur} mm/uur = {self.regen_m3_per_uur} m3/uur, bron: {bron})")
        elif regende and self.regen_mm_per_uur == 0:
            self._log("Het is gestopt met regenen")

    def weerbericht(self):
        start = self.sim_tijd.replace(minute=0)
        uren = []
        for i in range(1, 25):
            t = start + timedelta(hours=i)
            kans, mm, bron = self.verwachting(t)
            uren.append({"tijd": t.isoformat(timespec="minutes"), "neerslagkans_procent": kans,
                         "verwachte_neerslag_mm": mm, "bron": bron})
        dagen = []
        for i in range(3):
            d = self.sim_tijd.date() + timedelta(days=i)
            wd = KOP.weer_dagen.get(KOP.weer_datum(d))
            if wd:
                mm_dag = round(sum(m for _, m in wd["uren"].values()), 1)
                dagen.append({"datum": d.isoformat(), "bron": "Weertomaat",
                              "weertomaat_datum": KOP.weer_datum(d).isoformat(),
                              "max_neerslagkans_procent": max(k for k, _ in wd["uren"].values()),
                              "verwachte_neerslag_mm_dag": mm_dag,
                              "verwachte_instroom_bassin_m3": round(mm_dag * DAK_M2 / 1000),
                              "vorstwaarschuwing": wd["waarschuwingen"].get("vorst"),
                              "waarschuwingen": wd["waarschuwingen"]})
            else:
                kans, mm = WEERTYPES[self._dagtype(d)]
                mm_dag = round(24 * kans / 100 * mm, 1)
                dagen.append({"datum": d.isoformat(), "bron": "eigen weerbericht", "verwachting": self._dagtype(d),
                              "max_neerslagkans_procent": kans, "verwachte_neerslag_mm_dag": mm_dag,
                              "verwachte_instroom_bassin_m3": round(mm_dag * DAK_M2 / 1000)})
        return {"dakoppervlak_m2": DAK_M2, "uitleg": f"1 mm regen = {DAK_M2 / 1000:g} m3 naar het bassin",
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

    def stroomprijs(self):
        p = KOP.waarde("energie", "stroomprijs_eur_mwh")
        return (p, "Groep 4 - Energie") if p is not None else (STROOM_RESERVE_EUR_MWH, "eigen reserve")

    def _stap(self, minuten):
        uur = minuten / 60
        vorige_dag = self.sim_tijd.date()
        self.sim_tijd += timedelta(minutes=minuten)
        if self.sim_tijd.date() != vorige_dag:
            _daghistorie.append(self.dagsamenvatting(vorige_dag))
            self.liter_vandaag = self.kwh_vandaag = self.kosten_vandaag = 0.0
            self.suppletie_vandaag = self.nevel_liter_vandaag = self.gift_vandaag_m3 = 0.0
            self.regen_mm_vandaag = 0.0
            self.extremen = None

        if self.sim_tijd.minute == 0:
            _uurhistorie.append({"t": self.sim_tijd.isoformat(timespec="minutes"),
                                 "b": round(self.bassin_m3 / BASSIN_CAP_M3 * 100, 1),
                                 "s": round(self.silo_m3 / SILO_CAP_M3 * 100, 1),
                                 "r": self.regen_mm_per_uur, "p": 1 if self.pomp_aan else 0})
            self._regen_voor_dit_uur()
        self.regen_mm_vandaag += self.regen_mm_per_uur * uur

        # Regen naar het bassin, met overloop
        self.bassin_m3 += self.regen_m3_per_uur * uur
        if self.bassin_m3 > BASSIN_CAP_M3:
            self.bassin_overloop_m3 += self.bassin_m3 - BASSIN_CAP_M3
            self.bassin_m3 = BASSIN_CAP_M3

        # Suppletie met leidingwater als het bassin te ver zakt
        bassin_pct = self.bassin_m3 / BASSIN_CAP_M3 * 100
        if not self.suppletie_aan and bassin_pct < SUPPLETIE_AAN:
            self.suppletie_aan = True
            self._log(f"Suppletie leidingwater AAN (bassin onder {SUPPLETIE_AAN:g}%)")
        elif self.suppletie_aan and bassin_pct >= SUPPLETIE_UIT:
            self.suppletie_aan = False
            self._log(f"Suppletie leidingwater UIT (bassin weer {SUPPLETIE_UIT:g}%)")
        if self.suppletie_aan:
            m3 = SUPPLETIE_M3_PER_UUR * uur
            self.bassin_m3 += m3
            self.suppletie_vandaag += m3
            self.suppletie_totaal += m3

        # Pompregeling osmose (met stroomprijs)
        silo_pct = self.silo_m3 / SILO_CAP_M3 * 100
        bassin_pct = self.bassin_m3 / BASSIN_CAP_M3 * 100
        prijs, prijsbron = self.stroomprijs()
        duur = prijs > STROOM_DUUR_EUR_MWH and silo_pct >= STROOM_SILO_MIN
        if self.pomp_noodvul:
            # bijvullen ondanks dure stroom: doorlopen tot 10% boven de grens (geen geklapper)
            if silo_pct >= STROOM_SILO_MIN + 10 or prijs <= STROOM_DUUR_EUR_MWH:
                self.pomp_noodvul = False
            else:
                duur = False
        if self.pomp_aan:
            if silo_pct >= SILO_VOL:
                self._pomp(False, "silo vol (80%)")
            elif bassin_pct < BASSIN_DROOGLOOP:
                self._pomp(False, "bassin bijna leeg (droogloopbeveiliging)")
            elif duur:
                self._pomp(False, f"stroom duur ({prijs:g} EUR/MWh), wacht zolang silo boven {STROOM_SILO_MIN:g}%")
        elif silo_pct < POMP_HERSTART and bassin_pct >= BASSIN_DROOGLOOP + 2 and not duur:
            reden = "silo onder 70%, bijvullen"
            if silo_pct < STROOM_SILO_MIN and prijs > STROOM_DUUR_EUR_MWH:
                reden = f"silo onder {STROOM_SILO_MIN:g}%: bijvullen tot {STROOM_SILO_MIN + 10:g}% ondanks dure stroom"
                self.pomp_noodvul = True
            self._pomp(True, reden)

        if self.pomp_aan:
            liter = POMP_LITER_PER_UUR * uur
            self.bassin_m3 = max(0.0, self.bassin_m3 - liter / 1000 / OSMOSE_RENDEMENT)
            self.silo_m3 = min(SILO_CAP_M3, self.silo_m3 + liter / 1000)
            self.liter_vandaag += liter
            self.liter_totaal += liter
            kwh = liter / 1000 * OSMOSE_KWH_PER_M3
            self.kwh_vandaag += kwh
            self.kosten_vandaag += kwh * prijs / 1000

        # Gieten uit de silo: gift van de watergiftgroep, anders eigen model
        overdag = 6 <= self.sim_tijd.hour < 20
        gift_dag = KOP.waarde("watergift", "gift_m3_dag")
        if gift_dag is not None:
            gieten = (gift_dag / 14 if overdag else 0.0) * self.rng.uniform(0.9, 1.1)
            self.gieten_bron = "Kasdata watergift"
        else:
            gieten = (2.6 if overdag else 0.4) * self.rng.uniform(0.8, 1.2)
            self.gieten_bron = "eigen gietmodel"
        echt = min(self.silo_m3, gieten * uur)
        self.silo_m3 -= echt
        self.gift_vandaag_m3 += echt
        self.gieten_m3_per_uur = round(gieten, 2)

        # Nevelinstallatie: droge lucht + plaagrisico (groep 5)
        rv, self.rv_bron = self.kas_rv()
        risico = KOP.waarde("plaag", "risicoscore")
        alarm = KOP.waarde("plaag", "alarm")
        if rv is None or risico is None:
            aan, reden = False, "geen actuele plaagdata (reserve: uit)"
        elif rv < NEVEL_RV_GRENS and (risico >= NEVEL_RISICO_GRENS or alarm):
            aan, reden = True, f"RV {rv:g}% < {NEVEL_RV_GRENS:g}% en plaagrisico {risico:g}{' + alarm' if alarm else ''}"
        else:
            aan, reden = False, f"RV {rv:g}%, plaagrisico {risico:g}: niet nodig"
        if aan != self.nevel_aan:
            self._log(f"Nevelinstallatie {'AAN' if aan else 'UIT'}: {reden}")
        self.nevel_aan, self.nevel_reden = aan, reden
        if aan:
            liter = min(self.silo_m3 * 1000, NEVEL_LITER_PER_UUR * uur)
            self.silo_m3 -= liter / 1000
            self.nevel_liter_vandaag += liter

        b = self.bassin_m3 / BASSIN_CAP_M3 * 100
        si = self.silo_m3 / SILO_CAP_M3 * 100
        e = self.extremen
        self.extremen = [b, b, si, si] if e is None else [min(e[0], b), max(e[1], b), min(e[2], si), max(e[3], si)]
        self.controleer_meldingen()

    def dagsamenvatting(self, datum, lopend=False):
        e = self.extremen or [0, 0, 0, 0]
        return {"datum": datum.isoformat(), "lopend": lopend,
                "regen_mm": round(self.regen_mm_vandaag, 1),
                "regen_naar_bassin_m3": round(self.regen_mm_vandaag * DAK_M2 / 1000, 1),
                "gift_m3": round(self.gift_vandaag_m3, 1),
                "osmosewater_m3": round(self.liter_vandaag / 1000, 1),
                "suppletie_m3": round(self.suppletie_vandaag, 1),
                "nevel_liter": round(self.nevel_liter_vandaag),
                "stroom_kwh": round(self.kwh_vandaag, 1),
                "stroomkosten_eur": round(self.kosten_vandaag, 2),
                "bassin_min_procent": round(e[0], 1), "bassin_max_procent": round(e[1], 1),
                "silo_min_procent": round(e[2], 1), "silo_max_procent": round(e[3], 1)}

    def voorsimuleren(self, dagen):
        """Speel de afgelopen dagen alvast na, zodat er meteen geschiedenis is (eigen reserve-data)."""
        if dagen <= 0:
            return
        self.sim_tijd -= timedelta(days=dagen)
        for i in range(dagen * 1440):
            self._stap(1)
            if i % 5 == 4 and i >= dagen * 1440 - 288 * 5:
                _historie.append({"t": self.sim_tijd.isoformat(timespec="minutes"),
                                  "b": round(self.bassin_m3 / BASSIN_CAP_M3 * 100, 1),
                                  "s": round(self.silo_m3 / SILO_CAP_M3 * 100, 1),
                                  "r": self.regen_mm_per_uur, "p": 1 if self.pomp_aan else 0})
        self._log(f"Simulatie gestart: de afgelopen {dagen} dagen zijn voorgesimuleerd")
        self.start_echt = time.monotonic()
        self.gesimuleerd_min = 0

    def kas_rv(self):
        k = KOP.kasklimaat(self.sim_tijd)
        if k:
            return k["rv_procent"], "Dienst 2 - Klimaatsensoren"
        rv = KOP.waarde("plaag", "rv_procent")
        return (rv, "Groep 5 - Plaagdetectie") if rv is not None else (None, "geen")

    def controleer_meldingen(self):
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
            "suppletie": {
                "leidingwater_aan": self.suppletie_aan,
                "regeling": {"aan_onder_procent": SUPPLETIE_AAN, "uit_vanaf_procent": SUPPLETIE_UIT,
                             "m3_per_uur": SUPPLETIE_M3_PER_UUR},
                "vandaag_m3": round(self.suppletie_vandaag, 1),
                "totaal_m3": round(self.suppletie_totaal, 1),
            },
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
            "verbruik_gieten_m3_per_uur": self.gieten_m3_per_uur,
            "gieten_bron": self.gieten_bron,
            "gift_vandaag_m3": round(self.gift_vandaag_m3, 1),
            "nevel_vandaag_liter": round(self.nevel_liter_vandaag),
            "water_gegeven_door_groepen_liter": round(self.extern_gegeven_liter),
        }

    def osmose(self):
        prijs, bron = self.stroomprijs()
        return {
            "naam": "Osmose-installatie",
            "pomp_status": "aan" if self.pomp_aan else "uit",
            "reden": self.pomp_reden,
            "debiet_liter_per_uur": POMP_LITER_PER_UUR if self.pomp_aan else 0,
            "verwerkt_liter_vandaag": round(self.liter_vandaag),
            "verwerkt_liter_totaal": round(self.liter_totaal),
            "rendement_procent": round(OSMOSE_RENDEMENT * 100),
            "vermogen_kw": round(POMP_LITER_PER_UUR / 1000 * OSMOSE_KWH_PER_M3, 1) if self.pomp_aan else 0,
            "stroom_vandaag_kwh": round(self.kwh_vandaag, 1),
            "stroomkosten_vandaag_eur": round(self.kosten_vandaag, 2),
            "stroomprijs_eur_mwh": prijs,
            "stroomprijs_bron": bron,
            "regeling": {"uit_bij_silo_procent": SILO_VOL, "aan_onder_silo_procent": POMP_HERSTART,
                         "wacht_bij_stroom_boven_eur_mwh": STROOM_DUUR_EUR_MWH,
                         "wacht_alleen_als_silo_boven_procent": STROOM_SILO_MIN},
        }

    def nevel(self):
        return {
            "naam": "Nevelinstallatie (osmosewater)",
            "status": "aan" if self.nevel_aan else "uit",
            "reden": self.nevel_reden,
            "debiet_liter_per_uur": NEVEL_LITER_PER_UUR if self.nevel_aan else 0,
            "vandaag_liter": round(self.nevel_liter_vandaag),
            "kas_rv_procent": self.kas_rv()[0],
            "kas_rv_bron": self.kas_rv()[1],
            "plaag_risicoscore": KOP.waarde("plaag", "risicoscore"),
            "bron": "Groep 5 - Plaagdetectie" if KOP.vers("plaag") else "eigen reserve",
            "regeling": {"aan_als_rv_onder_procent": NEVEL_RV_GRENS,
                         "en_risicoscore_vanaf": NEVEL_RISICO_GRENS},
        }

    def weer(self):
        kans, mm, bron = self.verwachting(self.sim_tijd + timedelta(hours=1))
        uit = {
            "regent": self.regen_mm_per_uur > 0,
            "neerslag_mm_per_uur": self.regen_mm_per_uur,
            "regen_naar_bassin_m3_per_uur": self.regen_m3_per_uur,
            "bron": self.regen_bron,
            "volgend_uur": {"neerslagkans_procent": kans, "verwachte_neerslag_mm": mm, "bron": bron},
            "vorstwaarschuwing": KOP.vorst(self.sim_tijd.date()),
            "waarschuwingen": KOP.waarschuwingen(self.sim_tijd.date()),
        }
        if self.regen_bron != "Weertomaat":
            uit["verwachting_vandaag"] = self._dagtype(self.sim_tijd.date())
        return uit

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
        if self.suppletie_aan:
            uit.append({"code": "suppletie_leidingwater", "tekst": "Bassin wordt bijgevuld met leidingwater"})
        for soort, niveau in KOP.waarschuwingen(self.sim_tijd.date()).items():
            uit.append({"code": soort, "niveau": niveau,
                        "tekst": f"{soort.capitalize()}waarschuwing (Weertomaat, code {niveau}): {WEER_WAARSCHUWINGEN[soort]}"})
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
            "nevel": self.nevel(),
            "plaagdetectie": ({"bron": "Groep 5 - Plaagdetectie", **KOP.staat["plaag"]["waarden"]} if KOP.vers("plaag") else None),
            "meldingen": self.meldingen(),
            "kasklimaat": ({"bron": "Dienst 2 - Klimaatsensoren", "uur": self.sim_tijd.hour, **KOP.kasklimaat(self.sim_tijd)}
                           if KOP.kasklimaat(self.sim_tijd) else None),
            "groep6_waterdienst": KOP.groep6(),
            "koppelingen": {k: v["bron_nu"] for k, v in KOP.overzicht().items()},
        }

    # ---- metingen ----
    def nieuwe_meting(self):
        self.bijwerken()
        self.meting_nr += 1
        self.meetmoment = nu_iso()
        self.meet_mono = time.monotonic()
        _historie.append({"t": self.sim_tijd.isoformat(timespec="minutes"),
                          "b": round(self.bassin_m3 / BASSIN_CAP_M3 * 100, 1),
                          "s": round(self.silo_m3 / SILO_CAP_M3 * 100, 1),
                          "r": self.regen_mm_per_uur, "p": 1 if self.pomp_aan else 0})

    def meting(self):
        over = MEET_INTERVAL - (time.monotonic() - self.meet_mono)
        return {
            "meting_nr": self.meting_nr,
            "meetmoment": self.meetmoment,
            "interval_seconden": MEET_INTERVAL,
            "volgende_meting_over_seconden": max(0, round(over, 1)),
        }


SIM = Simulatie()


def meetlus():
    """Achtergrondthread: precies elke MEET_INTERVAL seconden een nieuwe (fictieve) meting."""
    volgende = time.monotonic()
    while True:
        try:
            with _lock:
                SIM.nieuwe_meting()
        except Exception as e:  # de meetlus mag nooit stoppen
            print("meetlus fout:", type(e).__name__, e)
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

    def _stuur_html(self, html):
        raw = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def do_OPTIONS(self):
        self._stuur(200, {})

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlparse(self.path)
        pad = url.path.rstrip("/") or "/"
        wil_json = parse_qs(url.query).get("format", [""])[0] == "json"
        if pad == "/dashboard" or (pad == "/" and not wil_json and "text/html" in (self.headers.get("Accept") or "")):
            return self._stuur_html(DASHBOARD_HTML)
        with _lock:
            simtijd = SIM.sim_tijd.isoformat(timespec="minutes")
            if pad == "/":
                body = {
                    "groep": GROEP,
                    "omschrijving": "Gesimuleerde watervoorraad van een fictief tuinbouwbedrijf (nepdata)",
                    "simulatie_snelheid": f"1 echte minuut = {SIM_SNELHEID:g} simulatieminuten",
                    "nieuwe_meting": f"elke {MEET_INTERVAL} seconden",
                    "endpoints": {
                        "GET /dashboard": "visueel dashboard (ook op / in een browser)",
                        "GET /historie": "laatste 288 metingen (24 simulatie-uren) + uurwaarden van 14 dagen",
                        "GET /dagoverzicht": "samenvatting per dag: regen, gift, osmose, suppletie, stroom, min/max",
                        "GET /data": "alles: weer, bassin, silo, osmose, nevel, meldingen",
                        "GET /bassin": "watermeter regenwaterbassin + instelbare grenzen + suppletie",
                        "GET /silo": "voorraadsilo osmosewater (m3 en %)",
                        "GET /osmose": "pompstatus, verwerkte liters, stroom en kosten",
                        "GET /nevel": "nevelinstallatie (gestuurd door plaagdetectie)",
                        "GET /weerbericht": "regen nu, komende 24 uur en 3 dagen (Weertomaat of eigen)",
                        "GET /koppelingen": "status van de koppelingen met de andere groepen",
                        "GET /groep6": "bassin en silo van groep 6 (waterdienst) naast die van ons",
                        "GET /meldingen": "actieve meldingen + laatste gebeurtenissen",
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
                body = {"groep": GROEP, "simulatie_tijd": simtijd, **SIM.bassin()}
            elif pad == "/silo":
                body = {"groep": GROEP, "simulatie_tijd": simtijd, **SIM.silo()}
            elif pad == "/osmose":
                body = {"groep": GROEP, "simulatie_tijd": simtijd, **SIM.osmose()}
            elif pad == "/nevel":
                body = {"groep": GROEP, "simulatie_tijd": simtijd, **SIM.nevel()}
            elif pad == "/weerbericht":
                body = {"groep": GROEP, "simulatie_tijd": simtijd, "nu": SIM.weer(), **SIM.weerbericht()}
            elif pad == "/historie":
                body = {"groep": GROEP, "uitleg": "t = simulatietijd, b = bassin %, s = silo %, r = regen mm/u, p = pomp aan (1) of uit (0)",
                        "aantal": len(_historie), "metingen": list(_historie),
                        "uren": list(_uurhistorie)}
            elif pad == "/dagoverzicht":
                body = {"groep": GROEP, "uitleg": "samenvatting per simulatiedag; de laatste regel is vandaag (lopend)",
                        "dagen": list(_daghistorie) + [SIM.dagsamenvatting(SIM.sim_tijd.date(), lopend=True)]}
            elif pad == "/groep6":
                g6 = KOP.groep6()
                body = {"groep": GROEP, "groep6_waterdienst": g6,
                        "vergelijking": None if g6 is None else {
                            "bassin_procent": {"wij": round(SIM.bassin_m3 / BASSIN_CAP_M3 * 100, 1), "groep6": g6["bassin_procent"]},
                            "silo_procent": {"wij": round(SIM.silo_m3 / SILO_CAP_M3 * 100, 1), "groep6": g6["silo_procent"]},
                            "pomp": {"wij": "aan" if SIM.pomp_aan else "uit", "groep6": g6["silo_pomp"]},
                        },
                        "toelichting": "Data van groep 6 ter vergelijking; onze eigen simulatie blijft leidend."}
            elif pad == "/koppelingen":
                body = {"groep": GROEP, "tijdstip": nu_iso(),
                        "uitleg": "Van andere groepen nemen we alleen getallen over; bij uitval gebruiken we een eigen reserve.",
                        "koppelingen": KOP.overzicht()}
            elif pad == "/meldingen":
                body = {"groep": GROEP, "meldingen": SIM.meldingen(),
                        "gebeurtenissen": list(_gebeurtenissen)[-20:][::-1]}
            elif pad == "/status":
                b, s, o = SIM.bassin(), SIM.silo(), SIM.osmose()
                body = {"groep": GROEP, "online": True, "tijdstip": nu_iso(),
                        "regent": SIM.regen_mm_per_uur > 0,
                        "bassin_procent": b["stand_procent"], "silo_procent": s["stand_procent"],
                        "silo_m3": s["stand_m3"], "osmosepomp": o["pomp_status"],
                        "nevel": "aan" if SIM.nevel_aan else "uit",
                        "aantal_meldingen": len(SIM.meldingen())}
            elif pad == "/instellingen":
                body = {"groep": GROEP, "bassin_min_procent": SIM.bassin_min,
                        "bassin_max_procent": SIM.bassin_max}
            elif pad == "/berichten":
                body = {"groep": GROEP, "aantal": len(_berichten), "berichten": list(_berichten)}
            else:
                return self._stuur(404, {"fout": "onbekend adres", "zie": "/"})
            if pad in ("/bassin", "/silo", "/osmose", "/nevel", "/weerbericht", "/meldingen", "/status"):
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
                return self._stuur(200, {
                    "groep": GROEP, "gegeven_liter": round(gegeven),
                    "gevraagd_liter": round(float(liter)),
                    "volledig": gegeven >= float(liter),
                    "silo": SIM.silo(), "meldingen": SIM.meldingen(),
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
                "van": schoon(inhoud.get("van") or inhoud.get("groep") or inhoud.get("naam"), 60),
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
    print("Koppelingen:", {k: (v or "uit") for k, v in KOPPEL_URLS.items()})
    t0 = time.monotonic()
    KOP.voor_start(SIM.sim_tijd.date(), VOORSIM_DAGEN)
    SIM.voorsimuleren(VOORSIM_DAGEN)
    print(f"Voorsimulatie {VOORSIM_DAGEN} dagen klaar in {time.monotonic() - t0:.1f} s")
    threading.Thread(target=meetlus, daemon=True).start()
    threading.Thread(target=KOP.lus, args=(SIM,), daemon=True).start()
    ThreadingHTTPServer((host, poort), Handler).serve_forever()
