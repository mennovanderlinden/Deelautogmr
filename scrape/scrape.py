"""Werkt data.json bij voor de deelautokaart GMR.

Bronnen: MyWheels (API), SnappCar (API), Greenwheels (locatiekaart op site.ridecheck.app
en tarieven van greenwheels.com). Bewonersinitiatieven staan in scrape/initiatieven.json en
worden met de hand bijgehouden. Draait maandelijks via GitHub Actions; lokaal: python3 scrape/scrape.py
"""
import datetime, json, os, re, subprocess, sys, tempfile, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
UA = {"User-Agent": "Mozilla/5.0 (deelautokaart GMR; gedragsbeweging.nl/deelautogmr)", "Accept": "application/json, text/html"}


def get(url, data=None, hdr=None):
    h = dict(UA); h.update(hdr or {})
    err = None
    for _ in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=60) as r:
                return r.read()
        except Exception as e:  # netwerkfout: even wachten en opnieuw
            err = e; time.sleep(3)
    raise err


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return json.load(f)


GEM = load("gemeenten.json")


def pip(x, y, ring):
    ins = False; j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]; xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            ins = not ins
        j = i
    return ins


def gem_of(lat, lng):
    for g in GEM:
        for poly in g["geom"]["coordinates"]:
            if pip(lng, lat, poly[0]) and not any(pip(lng, lat, h) for h in poly[1:]):
                return g["name"]
    return None


allc = [c for g in GEM for p in g["geom"]["coordinates"] for r in p for c in r]
BB = (min(c[1] for c in allc), max(c[1] for c in allc), min(c[0] for c in allc), max(c[0] for c in allc))


def num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


# ---------------- MyWheels ----------------
def mywheels():
    start = (datetime.datetime.now() + datetime.timedelta(days=1)).replace(hour=10, minute=0)
    body = {"jsonrpc": "2.0", "id": 1, "method": "search.map", "params": {
        "filter": {"onlyFavorites": False, "onlyAvailable": False},
        "timeFrame": {"startDate": start.strftime("%Y-%m-%d %H:%M"),
                      "endDate": (start + datetime.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M"), "adjusted": False},
        "locationPoint": {"latitudeMin": BB[0], "latitudeMax": BB[1], "longitudeMin": BB[2], "longitudeMax": BB[3]}}}
    res = json.loads(get("https://prod-api.mywheels.nl/api/", json.dumps(body).encode(), {"Content-Type": "application/json"}))["result"]
    sm = get("https://mywheels.nl/sitemap_resources.xml").decode()
    urls = {m.group(2): m.group(0) for m in re.finditer(r"https://mywheels\.nl/auto-huren/([a-z0-9-]+)/(\d+)", sm)}
    out = []
    for it in res["results"]:
        x = it["resource"]; g = gem_of(x["latitude"], x["longitude"])
        if not g:
            continue
        p = x.get("price") or {}
        city = x.get("city") or ""
        out.append({"model": f"{x.get('brand','')} {x.get('model','')}".strip(), "addr": (x.get("location") or "").strip(), "city": city,
                    "lat": round(x["latitude"], 5), "lng": round(x["longitude"], 5), "fuel": x.get("fuelType"),
                    "parking": x.get("parkingType"), "gem": g, "uur": num(p.get("hourRate")), "km": num(p.get("kilometerRate")),
                    "dag": num(p.get("dayRateTotal")),
                    "url": urls.get(str(x["id"])) or f"https://mywheels.nl/auto-huren/{city.lower().replace(' ', '-')}/{x['id']}"})
    return out


# ---------------- SnappCar ----------------
def snappcar():
    cars = {}
    for la, ln in [(51.84, 5.86), (51.98, 5.90), (51.93, 6.10), (51.80, 5.72), (52.03, 6.08), (51.90, 5.62), (51.76, 5.88), (51.92, 6.25)]:
        off = 0
        while True:
            d = json.loads(get(f"https://api.snappcar.nl/v2/search/query?country=NL&lat={la}&lng={ln}&max-distance=20000&limit=20&offset={off}&sort=distance"))
            res = d.get("results") or []
            tot = (d.get("sums") or {}).get("totalResults", 0)
            for c in res:
                cars[c["ci"]] = c
            off += 20
            if not res or off >= tot or off > 2000:
                break
            time.sleep(0.3)
    cache_f = os.path.join(HERE, "geocache.json")
    try:
        cache = load("geocache.json")
    except Exception:
        cache = {}

    def geocode(street, city):
        k = f"{street}|{city}"
        if k in cache:
            return cache[k]
        ll = None
        try:
            q = urllib.parse.quote(f"{street} {city}")
            d = json.loads(get(f"https://api.pdok.nl/bzk/locatieserver/search/v3_1/free?q={q}&fq=type:weg&rows=1&fl=centroide_ll,woonplaatsnaam"))
            doc = d["response"]["docs"][0]
            if doc["woonplaatsnaam"].lower() == city.lower():
                m = re.match(r"POINT\(([\d.]+) ([\d.]+)\)", doc["centroide_ll"])
                ll = [round(float(m.group(2)), 5), round(float(m.group(1)), 5)]
        except Exception:
            pass
        cache[k] = ll
        return ll

    out = []
    for ci, c in cars.items():
        car = c.get("car") or {}; a = car.get("address") or {}
        st, city = a.get("street"), a.get("city")
        if not st or not city:
            continue
        ll = geocode(st, city)
        if not ll:
            continue
        g = gem_of(*ll)
        if not g:
            continue
        pi = c.get("priceInformation") or {}
        model = f"{car.get('make','')} {car.get('model','')}".strip()
        slug = re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")
        out.append({"model": model, "jaar": car.get("year"), "straat": st, "wp": city, "lat": ll[0], "lng": ll[1], "gem": g,
                    "dag": num(pi.get("price")), "km": num(pi.get("pricePerKilometer")), "freekm": pi.get("freeKilometersPerDay"),
                    "keyless": 1 if (c.get("flags") or {}).get("isKeyless") else 0, "ev": 1 if car.get("fuelType") == "Electric" else 0,
                    "url": f"https://www.snappcar.nl/auto-huren/auto/{slug}/{ci}"})
    with open(cache_f, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=0, sort_keys=True)
    return out


# ---------------- Greenwheels ----------------
GW_CAT = {"small": "Compact", "medium": "Medium", "large": "Large", "transport": "Transport"}


def greenwheels():
    s = get("https://site.ridecheck.app/map?brand=greenwheels").decode()
    i = s.find("const locations =")
    if i < 0:
        raise RuntimeError("Greenwheels: locatielijst niet gevonden")
    depth = 0; j = s.find("(", i)
    while True:
        if s[j] == "(":
            depth += 1
        elif s[j] == ")":
            depth -= 1
            if depth == 0:
                break
        j += 1
    code = 'const BOOKING_URL="";\n' + s[i:s.find(";", j) + 1] + "\nprocess.stdout.write(JSON.stringify(locations));"
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(code); path = f.name
    locs = json.loads(subprocess.run(["node", path], capture_output=True, text=True, check=True).stdout)
    os.unlink(path)
    # tarieven (alleen 'vanaf'-prijzen worden gepubliceerd)
    t = get("https://www.greenwheels.com/tarieven").decode().replace('\\"', '"')
    tar = {}
    for m in re.finditer(r'"name":"(PRO\+|PRO|Regular)".*?"carPriceClasses":\[\{.*?"pricePerHour":\{[^}]*"amount":([\d.]+).*?"pricePerKm":\{[^}]*"amount":([\d.]+)', t):
        tar[m.group(1)] = [float(m.group(2)), float(m.group(3))]
    citypages = {}
    out = []
    for x in locs:
        g = gem_of(x["lat"], x["lng"])
        if not g:
            continue
        city = x.get("city") or ""
        slug = re.sub(r"[^a-z0-9]+", "-", city.lower()).strip("-")
        if slug not in citypages:
            try:
                urllib.request.urlopen(urllib.request.Request(f"https://www.greenwheels.com/auto-huren/{slug}", headers=UA, method="HEAD"), timeout=30)
                citypages[slug] = f"https://www.greenwheels.com/auto-huren/{slug}"
            except Exception:
                citypages[slug] = "https://www.greenwheels.com/auto-locaties"
        out.append({"addr": x.get("title", ""), "city": city, "lat": round(x["lat"], 5), "lng": round(x["lng"], 5),
                    "model": re.sub(r"\s+", " ", x.get("model") or ""), "ev": 1 if x.get("vehicleType") == "electric" else 0,
                    "cat": GW_CAT.get(x.get("category"), x.get("category") or ""), "gem": g, "url": citypages[slug]})
    return out, tar


def main():
    prev = {}
    try:
        with open(os.path.join(ROOT, "data.json"), encoding="utf-8") as f:
            prev = json.load(f)
    except Exception:
        pass
    data = {"updated": datetime.date.today().isoformat(), "gem": GEM, "ini": load("initiatieven.json")}
    errors = []
    for key, fn in [("mw", mywheels), ("sn", snappcar)]:
        try:
            data[key] = fn()
        except Exception as e:
            errors.append(f"{key}: {e}"); data[key] = prev.get(key, [])
    try:
        data["gw"], data["gwTarief"] = greenwheels()
    except Exception as e:
        errors.append(f"gw: {e}"); data["gw"] = prev.get("gw", []); data["gwTarief"] = prev.get("gwTarief", {})
    # veiligheidscheck: niet overschrijven met een lege of sterk gekrompen set
    for key in ("mw", "sn", "gw"):
        old_n = len(prev.get(key, []))
        if old_n and len(data[key]) < 0.5 * old_n:
            errors.append(f"{key}: maar {len(data[key])} auto's (was {old_n}), oude data behouden")
            data[key] = prev[key]
    data["errors"] = errors
    with open(os.path.join(ROOT, "data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"updated {data['updated']}: gw {len(data['gw'])}, mw {len(data['mw'])}, sn {len(data['sn'])}, ini {len(data['ini'])}")
    for e in errors:
        print("WAARSCHUWING", e)
    if len(errors) >= 3:
        sys.exit(1)


if __name__ == "__main__":
    main()
