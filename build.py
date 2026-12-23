# -*- coding: utf-8 -*-
"""
Pronóstico para Vuelo a Vela (POC) — sitios de parapente de las regiones Metropolitana y de Valparaíso.

Sustituye el boletín de la DMC (que dependía de la radiosonda de Santo Domingo 85586,
sin lanzamientos desde ~24-jul-2026) por un sondeo pronosticado de Open-Meteo.
Dos modelos seleccionables: GFS (NCEP) e ICON (DWD).

Uso:
    python3 build.py --fetch     # descarga data/<modelo>_<sitio>.json y reconstruye el HTML
    python3 build.py             # reconstruye el HTML con los JSON ya descargados

Para una versión diaria: cron con `--fetch` cada mañana y luego re-publicar
vuelo-a-vela-dashboard.html como Artifact (o servirlo estático).
"""
import json, math, time, datetime, html, pathlib, sys, base64, shutil, subprocess, os
from zoneinfo import ZoneInfo
import urllib.parse, urllib.request, urllib.error

HERE = pathlib.Path(__file__).parent
DATA = HERE / "data"
OUT = pathlib.Path(os.environ.get("OUT_HTML") or HERE.parent / "vuelo-a-vela-dashboard.html")
WEB = bool(os.environ.get("WEB_BUILD"))   # página web propia (no Artifact): HTML completo, sin botón de actualizar
CL = ZoneInfo("America/Santiago")

# Carta sinóptica de superficie del Servicio Meteorológico de la Armada de Chile.
# Archivo de URL fija que la Armada renueva cada ~6 h; se incrusta como data URI
# porque el sandbox del Artifact bloquea imágenes externas.
CARTA_URL = "https://web.directemar.cl/met/jturno/cartas/carta.jpg"
CARTA_PAGE = "https://meteoarmada.directemar.cl/meteo/cartas-sinopticas/carta-de-superficie-blanco-y-negro"

# Registro de pronósticos y encuesta (Supabase). La clave publicable es pública por diseño: con ella la
# página sólo puede agregar encuestas; no puede leer ni modificar nada (ver supabase/esquema.sql).
SUPABASE_URL = "https://sxrmxhetkgijorofzabp.supabase.co"
SUPABASE_KEY = "sb_publishable_jEUzJ6uqTZxWQaxsur6fsw_-e-hrhjj"

# clave, nombre, lat, lon, elev_despegue (m, del DEM salvo Vizcachas), nota
SITES = [
    ("lonquen", "Lonquén", -33.709, -70.842, 508, "Sector Recreo · Región Metropolitana"),
    ("donjoseluis", "Cerro Don José Luis", -33.645, -70.946, 485, "Talagante · Región Metropolitana"),
    ("lagunillas", "Lagunillas", -33.607, -70.282, 2483, "San José de Maipo · Región Metropolitana"),
    ("vizcachas", "Vizcachas",        -33.594000, -70.505000,  980, "Ladera W · Puente Alto / Camino al Volcán"),
    ("manzano", "El Manzano", -33.581, -70.379, 1245, "Cajón del Maipo · Región Metropolitana"),
    ("barriga", "Cuesta Barriga", -33.525, -70.923, 737, "Lo Prado · Región Metropolitana"),
    ("morro",     "Morro La Reina",   -33.465340, -70.482246, 2200, "Precordillera de La Reina · sobre Santiago oriente"),
    ("paidahue", "Paidahue", -33.44142, -70.501199, 1200, "Sector Paidahue · Región Metropolitana"),
    ("provincia", "Cerro Provincia", -33.424999, -70.439, 2717, "El Arrayán · Región Metropolitana"),
    ("altovizcachas", "Alto las Vizcachas", -33.423835, -70.478112, 1800, "Parque Cordillera · Región Metropolitana"),
    ("naranjo",   "Alto del Naranjo", -33.399433, -70.453362, 1890, "Ruta a Cerro Provincia · sube-y-baja largo, sin retirada fácil"),
    ("piramide",  "Pirámide",         -33.3813645, -70.6079658, 730, "Sector La Pirámide · extremo norte del cerro San Cristóbal"),
    ("alamain", "El Alamaín", -33.369999, -70.618, 947, "Santiago · Región Metropolitana"),
    ("pochoco", "Pochoco", -33.357999, -70.452, 1640, "Pochoco Flypark · El Arrayán · Región Metropolitana"),
    ("farellones", "Farellones", -33.348999, -70.305, 2571, "Alta cordillera · Región Metropolitana"),
    ("blackpark", "Black Park", -33.331, -70.667, 759, "Huechuraba · Región Metropolitana"),
    ("franciscano", "Franciscano", -33.319, -70.262, 3545, "Alta cordillera · Farellones · Región Metropolitana"),
    ("santuario", "Santuario de la Naturaleza", -33.313, -70.475, 1505, "La Dehesa · Región Metropolitana"),
    ("arqueado",  "Cerro Arqueado",   -33.300809, -70.513277, 1490, "Club de Vuelo Cerro Arqueado · cordón norte de la RM, sobre Chicureo"),
    ("pelados", "Los Pelados", -33.278, -70.48, 2148, "La Dehesa · Región Metropolitana"),
    ("batuco", "Batuco", -33.183, -70.822, 780, "Batuco · Región Metropolitana"),
    ("colina", "Colina", -33.174, -70.648, 705, "Colina · Región Metropolitana"),
    ("mirasol", "Mirasol", -33.319, -71.652, 35, "Costa · Algarrobo · Región de Valparaíso"),
    ("tunquen", "Tunquén", -33.295, -71.651, 30, "Costa · Tunquén · Región de Valparaíso"),
    ("olmue",     "Olmué",            -33.0022203, -71.1545331,  522, "Cordillera de la Costa · valle de Olmué, Región de Valparaíso"),
    ("saavedra", "Morro Saavedra", -32.957, -70.698, 1321, "Sector Casuto · Región de Valparaíso"),
    ("renaca", "Reñaca", -32.948206, -71.547211, 70, "Costa · Viña del Mar · Región de Valparaíso"),
    ("pataguas",  "Las Pataguas",     -32.9015953, -71.1877835,  396, "Cordillera de la Costa · sector Las Pataguas, Región de Valparaíso"),
    ("lomas2", "Lomas del Rincón II", -32.734, -71.357, 469, "Lomas del Rincón · Región de Valparaíso"),
    ("lomas", "Lomas del Rincón", -32.697, -71.354, 672, "Lomas del Rincón · Región de Valparaíso"),
    ("maitencillo", "Maitencillo",   -32.6781747, -71.4420759,   56, "Costa · Maitencillo, Región de Valparaíso"),
    ("entrenamiento", "Cerro Entrenamiento", -32.674, -70.684, 843, "Rinconada de Silva · Región de Valparaíso"),
    ("mantos", "Los Mantos", -32.673, -70.901, 1304, "Los Cerrillos · Región de Valparaíso"),
    ("almendro", "Cerro El Almendro", -32.67, -70.571, 1891, "Campos de Ahumada · Región de Valparaíso"),
]

# siglas para los selectores (los títulos conservan el nombre completo)
CODES = {"vizcachas": "VIZ", "morro": "MRN", "naranjo": "NJO", "piramide": "PIR", "arqueado": "ARQ", "olmue": "OLM", "pataguas": "PAT", "maitencillo": "MAI",
    "lonquen": "LNQ", "donjoseluis": "DJL", "lagunillas": "LAG", "manzano": "MNZ", "barriga": "BAR",
    "paidahue": "PAI", "provincia": "PRV", "altovizcachas": "AVZ", "alamain": "ALM", "pochoco": "POC",
    "farellones": "FAR", "blackpark": "BLP", "franciscano": "FRA", "santuario": "SAN", "pelados": "PEL",
    "batuco": "BTC", "colina": "CLN", "mirasol": "MIR", "tunquen": "TUN", "saavedra": "SAA",
    "renaca": "REN", "lomas2": "LR2", "lomas": "LR1", "entrenamiento": "ENT",
    "mantos": "MAN", "almendro": "ADR"}
REGION = {"olmue": "Región de Valparaíso", "pataguas": "Región de Valparaíso", "maitencillo": "Región de Valparaíso",
    "mirasol": "Región de Valparaíso", "tunquen": "Región de Valparaíso", "saavedra": "Región de Valparaíso", "renaca": "Región de Valparaíso",
    "lomas2": "Región de Valparaíso", "lomas": "Región de Valparaíso", "entrenamiento": "Región de Valparaíso", "mantos": "Región de Valparaíso", "almendro": "Región de Valparaíso"}
DEF = [s[0] for s in SITES].index("arqueado")   # despegue que se muestra al abrir la página

# clave, id Open-Meteo, etiqueta, nota corta
MODELS = [
    ("gfs",  "gfs_seamless",  "GFS",  "NCEP · ~13 km"),
    ("icon", "icon_seamless", "ICON", "DWD · ~13 km · capa límite e índice de levantamiento calculados aquí"),
]

LEVELS = [925, 850, 800, 700, 600, 500, 400, 300]
TABLE_ALTS = [1200, 1700, 2200, 2700, 3200, 3700, 4200, 4700]  # m MSL, como el boletin DMC
DRY = 9.8   # °C/km adiabática seca

_BASE = datetime.datetime.now(CL).date()
DAYS = [(_BASE + datetime.timedelta(days=n)).isoformat() for n in (0, 1, 2)]

_PL = ",".join(f"{v}_{L}hPa" for L in LEVELS for v in
               ("temperature", "relative_humidity", "wind_speed", "wind_direction",
                "geopotential_height", "cloud_cover"))
HOURLY = ("temperature_2m,dew_point_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,"
          "wind_gusts_10m,cloud_cover,cloud_cover_low,cloud_cover_mid,cloud_cover_high,"
          "precipitation,precipitation_probability,shortwave_radiation,cape,lifted_index,convective_inhibition,"
          "boundary_layer_height,pressure_msl,surface_pressure," + _PL)


def _download(url, tries=5, timeout=60):
    """GET con reintentos: desde un runner compartido los timeouts de red son esporádicos."""
    import time
    for n in range(1, tries + 1):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            if n == tries:
                raise
            print(f"  reintento {n}/{tries - 1} tras error: {e}")
            time.sleep(6 * n)


def _km(la1, lo1, la2, lo2):
    p = math.pi / 180
    a = math.sin((la2 - la1) * p / 2) ** 2 + math.cos(la1 * p) * math.cos(la2 * p) * math.sin((lo2 - lo1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))


PAUSE = 1.2   # s entre despegues y modelo; cada petición cuenta como ~7 llamadas (límite gratuito: 600/min)


def _jobs():
    """Una descarga por archivo: (nombre, destino, url, pausa posterior)."""
    for mkey, mid, *_ in MODELS:
        for skey, name, lat, lon, *_ in SITES:
            q = urllib.parse.urlencode({
                "latitude": lat, "longitude": lon, "timezone": "America/Santiago",
                "forecast_days": 7, "models": mid,
                "daily": "temperature_2m_max,sunrise,sunset", "hourly": HOURLY})
            yield f"{mkey} {skey}", DATA / f"{mkey}_{skey}.json", "https://api.open-meteo.com/v1/forecast?" + q, PAUSE
    # 7 días (GFS) por sitio: sólo nubes, lluvia, temperatura y viento
    for skey, name, lat, lon, *_ in SITES:
        q = urllib.parse.urlencode({
            "latitude": lat, "longitude": lon, "timezone": "America/Santiago",
            "forecast_days": 7, "models": "gfs_seamless",
            "hourly": "temperature_2m,cloud_cover,precipitation,wind_speed_10m,wind_direction_10m,wind_gusts_10m"})
        yield f"week {skey}", DATA / f"week_{skey}.json", "https://api.open-meteo.com/v1/forecast?" + q, 0.2


def _bajar(path, url):
    """Descarga y guarda; si algo falla, el archivo anterior queda intacto."""
    try:
        raw = _download(url, tries=1, timeout=30)
    except urllib.error.HTTPError as e:
        # si el modelo no ofrece probabilidad de lluvia, se pide sin ella
        if e.code != 400 or "precipitation_probability" not in url:
            raise
        raw = _download(url.replace("precipitation_probability%2C", ""), tries=1, timeout=30)
    json.loads(raw)["hourly"]   # una respuesta cortada o de error no reemplaza a la anterior
    path.write_bytes(raw)


def fetch():
    """Dos vueltas: la segunda pide sólo lo que falló. Lo que siga fallando conserva el dato anterior
    y se vuelve a intentar en la siguiente actualización programada."""
    DATA.mkdir(exist_ok=True)
    pending = list(_jobs())
    for n in (1, 2):
        failed = []
        for job in pending:
            label, path, url, pause = job
            try:
                _bajar(path, url)
                print("fetched", label, flush=True)
            except Exception as e:
                print(f"  falló {label}: {e}", flush=True)
                failed.append(job)
            time.sleep(pause)
        pending = failed
        if not pending or n == 2:
            break
        print(f"segunda vuelta: {len(pending)} descargas que fallaron")
        time.sleep(20)
    if pending:
        print("sin datos nuevos (queda lo anterior):", ", ".join(j[0] for j in pending))
    fetch_carta()


def _usable(skey):
    """Hay datos de ambos modelos, nuevos o anteriores, que todavía cubren los tres días de la página."""
    for mkey, *_ in MODELS:
        f = DATA / f"{mkey}_{skey}.json"
        if not f.exists() or not any(t.startswith(DAYS[-1]) for t in load(mkey, skey)["hourly"]["time"]):
            return False
    return True


def _fetched_at(skey):
    """Hora de descarga del dato más antiguo que usa el despegue."""
    return datetime.datetime.fromtimestamp(min((DATA / f"{m[0]}_{skey}.json").stat().st_mtime for m in MODELS), CL)


def fetch_carta():
    """Baja la carta sinóptica de superficie de la Armada y, si hay `sips`, la recomprime."""
    raw = DATA / "carta_raw.jpg"
    out = DATA / "carta.jpg"
    try:
        req = urllib.request.Request(CARTA_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            raw.write_bytes(r.read())
    except Exception as e:
        print("carta sinóptica no disponible:", e)
        return
    if shutil.which("sips"):
        try:
            subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "62",
                            str(raw), "--out", str(out)], check=True, capture_output=True)
        except Exception:
            shutil.copy(raw, out)
    else:
        shutil.copy(raw, out)
    print("fetched carta sinóptica", out.stat().st_size, "bytes")


def load(mkey, skey):
    return json.load(open(DATA / f"{mkey}_{skey}.json"))


def kmh_to_kt(v): return v / 1.852

def deg_to_card(d):
    dirs = ["N","NNE","NE","ENE","E","ESE","SE","SSE","S","SSW","SW","WSW","W","WNW","NW","NNW"]
    return dirs[int((d % 360) / 22.5 + 0.5) % 16]

def deg_range(d):
    lo = int(round((d - 10) % 360, -1)) % 360
    return f"{lo:03d}-{(lo + 20) % 360:03d}"

def wind_sev(v):
    """Nivel 0–4 de intensidad / peligrosidad del viento en km/h para el color de la tabla."""
    return 0 if v < 12 else 1 if v < 22 else 2 if v < 32 else 3 if v < 45 else 4

def wind_arrow(d):
    """Flecha que apunta hacia dónde sopla el viento (corriente abajo); d = dirección de procedencia."""
    return (f'<svg class="warr" viewBox="0 0 12 12" aria-hidden="true" '
            f'style="transform:rotate({(d + 180) % 360:.0f}deg)">'
            f'<path d="M6 1.5V10M6 1.5 3.3 5.2M6 1.5 8.7 5.2"/></svg>')

def interp_profile(hourly, i, elev, t2m):
    """Lista (h_msl, T, u, v) ordenada por altura, incluyendo superficie."""
    pts = [(elev, t2m, None, None)]
    for L in LEVELS:
        gh = hourly[f"geopotential_height_{L}hPa"][i]
        T = hourly[f"temperature_{L}hPa"][i]
        sp = hourly[f"wind_speed_{L}hPa"][i]
        wd = hourly[f"wind_direction_{L}hPa"][i]
        if gh is None or T is None or gh <= elev:
            continue
        u = None if sp is None else -sp * math.sin(math.radians(wd))
        v = None if sp is None else -sp * math.cos(math.radians(wd))
        pts.append((gh, T, u, v))
    pts.sort(key=lambda p: p[0])
    return pts

def sample_temp(pts, z):
    for (z0, T0, *_), (z1, T1, *_) in zip(pts, pts[1:]):
        if z0 <= z <= z1:
            f = (z - z0) / (z1 - z0) if z1 != z0 else 0
            return T0 + f * (T1 - T0)
    return pts[0][1] if z < pts[0][0] else pts[-1][1]

def sample_wind(pts, z):
    wpts = [p for p in pts if p[2] is not None]
    if not wpts:
        return 0.0, 0.0
    for (z0, _, u0, v0), (z1, _, u1, v1) in zip(wpts, wpts[1:]):
        if z0 <= z <= z1:
            f = (z - z0) / (z1 - z0) if z1 != z0 else 0
            u, v = u0 + f * (u1 - u0), v0 + f * (v1 - v0)
            return math.hypot(u, v), math.degrees(math.atan2(-u, -v)) % 360
    z0, _, u0, v0 = wpts[0]
    return math.hypot(u0, v0), math.degrees(math.atan2(-u0, -v0)) % 360

def ti_top(pts, t_surf, elev):
    """Tope de convección seca: adiabática seca desde (elev, t_surf) hasta cortar el entorno."""
    z = elev + 50
    while z <= elev + 6000:
        parcel = t_surf - DRY * (z - elev) / 1000.0
        if parcel <= sample_temp(pts, z):
            return z
        z += 40
    return elev + 6000

def _uv(spd, d):
    return -spd * math.sin(math.radians(d)), -spd * math.cos(math.radians(d))

def _spd_dir(u, v):
    return math.hypot(u, v), math.degrees(math.atan2(-u, -v)) % 360

def shear_analysis(h, i, elev, top=4500):
    """Cizalla del viento: altura donde el viento gira de sur (valle) a norte y diferencia vectorial
    entre 300 m bajo y 300 m sobre ese punto. También la capa de máxima diferencia."""
    w = [(elev + 10, *_uv(h["wind_speed_10m"][i], h["wind_direction_10m"][i]))]
    for L in LEVELS:
        gh, sp, wd = (h[f"{k}_{L}hPa"][i] for k in ("geopotential_height", "wind_speed", "wind_direction"))
        if gh is not None and sp is not None and gh > elev + 100:
            w.append((gh, *_uv(sp, wd)))
    w.sort()
    def at(z):
        if z <= w[0][0]: return w[0][1], w[0][2]
        for (z0, u0, v0), (z1, u1, v1) in zip(w, w[1:]):
            if z0 <= z <= z1:
                f = (z - z0) / (z1 - z0) if z1 != z0 else 0
                return u0 + f * (u1 - u0), v0 + f * (v1 - v0)
        return w[-1][1], w[-1][2]
    def layer(z):
        a, b = at(z - 300), at(z + 300)
        return {"z": z, "delta": math.hypot(b[0] - a[0], b[1] - a[1]), "below": _spd_dir(*a), "above": _spd_dir(*b)}
    zs = list(range(int(elev) + 100, top + 1, 50))
    rot = next((layer(z) for p, z in zip(zs, zs[1:]) if at(p)[1] > 0 >= at(z)[1]), None)   # v>0 = viento sur
    return {"rot": rot, "max": max((layer(z) for z in zs), key=lambda x: x["delta"])}

def shear_cat(delta):
    return ("DÉBIL", "go") if delta < 10 else ("MODERADA", "cau") if delta < 20 else ("FUERTE", "no")


def stability(pts, base, ground, cape, li):
    """Estabilidad del aire a las 14 h. Gradiente: cuánto se enfría el ambiente por km en 1500 m desde el
    despegue, sin los primeros 300 m sobre el suelo (ahí el calor de superficie lo exagera).
    Inversión: base de la primera capa (hasta 1800 m sobre el despegue) donde la temperatura sube."""
    z0 = max(base, ground + 300)
    lapse = (sample_temp(pts, z0) - sample_temp(pts, z0 + 1500)) / 1.5
    inv = next((z for z in range(base, base + 1801, 100)
                if sample_temp(pts, z + 100) - sample_temp(pts, z) > 0.05), None)
    convective = cape >= 300 or (li is not None and li <= -3)
    return lapse, inv, convective

def stab_cat(lapse, convective):
    """Estado según el gradiente en °C/km (9,8 es la adiabática seca, ~6 la húmeda) y la convección profunda."""
    if convective: return "MUY INESTABLE", "no"
    if lapse >= 8: return "INESTABLE", "go"
    if lapse >= 6.5: return "LEVEMENTE INESTABLE", "go"
    if lapse >= 4: return "ESTABLE", "cau"
    return "MUY ESTABLE", "cau"


SEV = {"go": 0, "cau": 1, "no": 2}
# la pregunta no es si se puede volar, sino si es recomendable
REC = [("RECOMENDABLE", "go"), ("CON PRECAUCIÓN", "cau"), ("POCO RECOMENDABLE", "no")]

USE_W = 1.0   # m/s: con menos ascenso un parapente (cae ~1 m/s) casi no sube


def therm_at(z, ground, top, wstar):
    """Fuerza estimada de la térmica a la altura z: nula en suelo y tope, máxima (w*) a un cuarto de la capa."""
    zi = top - ground
    if zi < 350 or z > top:
        return 0.0
    x = max((z - ground) / zi, 0.03)
    return wstar * min(1.0, x ** (1 / 3) * (1 - x) / 0.4725)


def usable_top(ground, top, wstar):
    """Techo útil: la altura más alta donde la térmica todavía llega a USE_W; None si nunca llega."""
    for s in range(100, 0, -1):
        z = ground + (top - ground) * s / 100
        if therm_at(z, ground, top, wstar) >= USE_W:
            return z
    return None


def day_indices(t, day):
    return [k for k, ts in enumerate(t) if ts.startswith(day) and 8 <= int(ts[11:13]) <= 21]


def analyse(site, day, model):
    skey, name, lat, lon, elev_real, note = site
    mkey, mid, mlabel, mnote = model
    d = load(mkey, skey); h = d["hourly"]; t = h["time"]
    elev = d["elevation"]
    di = day_indices(t, day)
    i18 = t.index(f"{day}T14:00")

    def _hm(s):
        return int(s[11:13]) + int(s[14:16]) / 60.0
    try:
        dd = d["daily"]["time"].index(day)
        sunrise, sunset = _hm(d["daily"]["sunrise"][dd]), _hm(d["daily"]["sunset"][dd])
    except Exception:
        sunrise, sunset = 7.5, 19.0

    tmax = max(h["temperature_2m"][k] for k in di)
    tmin = min(h["temperature_2m"][k] for k in di)
    hour_tmax = int(t[max(di, key=lambda k: h["temperature_2m"][k])][11:13])
    dall = [k for k, ts in enumerate(t) if ts.startswith(day)]          # día completo: la mínima es la de la madrugada
    k_hi = max(dall, key=lambda k: h["temperature_2m"][k]); k_lo = min(dall, key=lambda k: h["temperature_2m"][k])
    tmax_d, tmin_d = h["temperature_2m"][k_hi], h["temperature_2m"][k_lo]
    hour_hi, hour_lo = int(t[k_hi][11:13]), int(t[k_lo][11:13])
    rh_day = [h["relative_humidity_2m"][k] for k in di if h["relative_humidity_2m"][k] is not None]
    rh_lo, rh_hi = (min(rh_day), max(rh_day)) if rh_day else (0, 0)
    rh_mid = h["relative_humidity_2m"][i18]
    td_mid = h["dew_point_2m"][i18]
    qnh = round(h["pressure_msl"][i18])

    pts18 = interp_profile(h, i18, elev, h["temperature_2m"][i18])

    # presión (hPa) por altura: interpolación log-P sobre la altura geopotencial del modelo
    ghp = sorted((h[f"geopotential_height_{L}hPa"][i18], L) for L in LEVELS
                 if h[f"geopotential_height_{L}hPa"][i18] is not None)
    def press_at(z):
        if not ghp:
            return round(1013.25 * (1 - 2.25577e-5 * z) ** 5.25588)
        if z <= ghp[0][0]:
            z0, p0 = ghp[0]; return round(p0 * math.exp((z0 - z) / 7500.0))
        if z >= ghp[-1][0]:
            z0, p0 = ghp[-1]; return round(p0 * math.exp((z0 - z) / 7500.0))
        for (z0, p0), (z1, p1) in zip(ghp, ghp[1:]):
            if z0 <= z <= z1:
                f = (z - z0) / (z1 - z0)
                return round(math.exp(math.log(p0) + f * (math.log(p1) - math.log(p0))))
        return None

    rows = []
    for z in TABLE_ALTS:
        sp, wd = sample_wind(pts18, z)
        T = sample_temp(pts18, z)
        lo = max(0, int(round(sp / 5.0)) * 5)      # viento en km/h, banda de 10
        rows.append({"alt": z, "hpa": press_at(z), "dir": deg_range(wd), "wd": wd,
                     "kmh": f"{lo:02d}-{lo + 10:02d}",
                     "kmh_val": sp, "wsev": wind_sev(sp),
                     "temp": (f"M{abs(round(T)):02d}" if round(T) < 0 else f"{round(T):02d}"),
                     "neg": round(T) < 0})

    blh_native_avail = any(h["boundary_layer_height"][k] is not None for k in di)
    top_src = "capa límite del modelo" if blh_native_avail else "método del índice térmico"

    prof = []
    for k in di:
        hh = int(t[k][11:13])
        t2 = h["temperature_2m"][k]; td = h["dew_point_2m"][k]
        pp = interp_profile(h, k, elev, t2)
        blh_n = h["boundary_layer_height"][k]
        if blh_n is not None and blh_n > 0:
            top = elev + blh_n
        else:
            top = ti_top(pp, t2, elev)
        zi = max(0.0, top - elev)
        lcl = elev + max(0.0, 122 * (t2 - td))
        sw = h["shortwave_radiation"][k] or 0
        Hs = max(0.0, 0.16 * sw - 15)
        wstar = (9.8 / 285.0 * (Hs / (1.2 * 1005.0)) * zi) ** (1/3) if zi > 0 and Hs > 0 else 0.0
        # perfil vertical de nubosidad: cloud_cover en cada nivel de presión, a su altura
        ccol = [(elev + 40, h["cloud_cover_low"][k] or 0)]
        for L in LEVELS:
            gh = h[f"geopotential_height_{L}hPa"][k]
            cc = h[f"cloud_cover_{L}hPa"][k]
            if gh is not None and cc is not None and gh > elev + 40:
                ccol.append((gh, cc))
        ccol.sort()
        prof.append({"h": hh, "top": top, "lcl": lcl, "wstar": wstar,
                     "t2": t2, "sw": sw, "zi": zi, "active": zi >= 350 and sw >= 150,
                     "cl_lo": h["cloud_cover_low"][k] or 0, "cl_mid": h["cloud_cover_mid"][k] or 0,
                     "cl_hi": h["cloud_cover_high"][k] or 0, "ccol": ccol,
                     "pr": h["precipitation"][k] or 0})

    mid_hours = [p for p in prof if 11 <= p["h"] <= 16]
    top_max = max((p["top"] for p in mid_hours), default=elev)
    lcl_min = min((p["lcl"] for p in mid_hours), default=elev + 4000)
    act = [p for p in mid_hours if p["active"]] or mid_hours
    wbar = sum(p["wstar"] for p in act) / len(act) if act else 0
    wmax = max((p["wstar"] for p in mid_hours), default=0)
    netto_bar = max(0.0, 0.8 * wbar - 1.0)

    cumulus = lcl_min < top_max - 80
    ceiling = min(top_max, lcl_min) if cumulus else top_max
    band = max(0, ceiling - elev_real)
    # techo útil del día: el mejor de las horas centrales (sin pasar la base de nube); el despegue si no hay
    uses = []
    for p in mid_hours:
        u = usable_top(elev, p["top"], p["wstar"])
        if u is not None:
            uses.append(min(u, p["lcl"]) if p["lcl"] < p["top"] - 80 else u)
    ceil_use = max([elev_real] + uses)

    active_hours = [p["h"] for p in prof if p["active"]]
    win = (min(active_hours), max(active_hours) + 1) if active_hours else None

    # viento dentro de la banda volable: del despegue al techo, muestreado cada ~300 m
    z_floor = elev_real
    z_ceil = max(ceiling, elev_real + 400)
    n_s = max(3, int(round((z_ceil - z_floor) / 300)) + 1)
    zs = [z_floor + (z_ceil - z_floor) * k / (n_s - 1) for k in range(n_s)]
    wl = [sample_wind(pts18, z)[0] for z in zs]
    wmean = sum(wl) / len(wl)
    wpk = max(wl)
    wpk_z = zs[wl.index(wpk)]
    band_lo, band_hi = round(z_floor, -2), round(z_ceil, -2)
    def pen_rate(v):
        if v < 15: return "BUENA", "go"
        if v < 25: return "REGULAR", "cau"
        if v < 35: return "MARGINAL", "cau"
        return "MALA", "no"
    pen_ave, pen_max = pen_rate(wmean), pen_rate(wpk)

    # viento y rachas en superficie (10 m) durante la franja de vuelo
    fly = [k for k in di if 10 <= int(t[k][11:13]) <= 19]
    w10 = [h["wind_speed_10m"][k] for k in fly]
    g10 = [h["wind_gusts_10m"][k] for k in fly if h["wind_gusts_10m"][k] is not None]
    w10_bar = sum(w10) / len(w10) if w10 else 0.0
    gust_max = max(max(g10), w10_bar) if g10 else None   # el campo de rachas del GFS a veces < viento medio
    gust_hour = int(t[fly[max(range(len(fly)), key=lambda n: h["wind_gusts_10m"][fly[n]] or 0)]][11:13]) if g10 else None
    gust_factor = (gust_max / max(w10_bar, 1.0)) if gust_max else None
    if gust_max is None:
        surf = ("n/d", None, "el modelo no entrega rachas")
    elif gust_max >= 38 or w10_bar >= 25:
        surf = ("FUERTE", "no", "")
    elif gust_max >= 26 or w10_bar >= 16:
        surf = ("MODERADO", "cau", "")
    else:
        surf = ("SUAVE", "go", "")

    cape = h["cape"][i18] or 0
    cape_day = max((h["cape"][k] or 0) for k in di)
    li = h["lifted_index"][i18]          # None en ICON (Open-Meteo no lo publica)
    lapse, inv_z, convective = stability(pts18, elev_real, round(elev), cape_day, li)
    ccmid = max((h["cloud_cover_mid"][k] or 0) for k in di)
    cchigh = max((h["cloud_cover_high"][k] or 0) for k in di)
    if cape_day >= 300 or (li is not None and li <= -3):
        overdev = ("ALTO", "no", "Probable sobredesarrollo en la tarde.")
    elif cape_day >= 120 or (li is not None and li <= -1) or (ccmid >= 55 and cumulus):
        overdev = ("MODERADO", "cau", "Posible crecimiento vertical de cúmulos sobre el relieve.")
    else:
        overdev = ("BAJO", "go", "Sin señales de sobredesarrollo.")

    if cumulus:
        nubes = f"Cúmulos de buen tiempo, base ~{round(lcl_min, -1):.0f} m MSL."
    elif cchigh >= 40:
        nubes = f"Térmica azul; nubosidad alta {round(cchigh)}%."
    else:
        nubes = "Térmica azul (sin cúmulos que marquen la ascendencia)."

    # lluvia del día y en la franja de vuelo
    rain_day = sum(p["pr"] for p in prof)
    fly_p = [p for p in prof if 10 <= p["h"] <= 19]
    rain_fly = sum(p["pr"] for p in fly_p)
    rain_hrs = sum(1 for p in fly_p if p["pr"] >= 0.1)
    pp = [h.get("precipitation_probability", [None] * len(t))[k] for k in fly]
    pp = [x for x in pp if x is not None]
    rain_prob = max(pp) if pp else None
    if rain_fly >= 1.0 or rain_day > 1.0 or (rain_prob is not None and rain_prob >= 60):
        rain = ("PROBABLE", "no")
    elif rain_day >= 0.2 or (rain_prob is not None and rain_prob >= 25):
        rain = ("POSIBLE", "cau")
    else:
        rain = ("SIN LLUVIA", "go")
    # viento en el tope de la térmica (14:00)
    wtop, wtop_dir = sample_wind(pts18, ceiling)
    wtop_rate = pen_rate(wtop)
    # intensidad de las térmicas
    therm = ("FUERTE", "go") if wbar >= 2.2 else ("MODERADA", "go") if wbar >= 1.4 else ("DÉBIL", "cau") if wbar >= 0.8 else ("MUY DÉBIL", "no")

    pmsl = [h["pressure_msl"][k] for k in di]
    dp = pmsl[-1] - pmsl[0]
    sp500, wd500 = sample_wind(pts18, 5600)
    synop = []
    if qnh >= 1018 and abs(dp) <= 1.5:
        synop.append("Dorsal en altura y alta presión en superficie: subsidencia, aire seco e inversión que limita el techo.")
    elif dp <= -2:
        synop.append("Presión en descenso: se aproxima una vaguada; gradiente y nubosidad en aumento hacia el final del período.")
    elif dp >= 2:
        synop.append("Presión en ascenso tras el paso de un sistema: mejora progresiva, aire aún algo inestable y húmedo.")
    else:
        synop.append("Situación sinóptica sin forzamiento marcado.")
    if band < 400:
        synop.append(f"Banda de trabajo estrecha (~{band:.0f} m sobre el despegue).")
    elif band < 900:
        synop.append(f"Banda de trabajo moderada (~{band:.0f} m sobre el despegue).")
    else:
        synop.append(f"Buena banda de trabajo (~{band:.0f} m sobre el despegue).")
    if wmean >= 25:
        synop.append("Viento fuerte en cota de vuelo.")
    elif wmean >= 15:
        synop.append("Viento moderado en altura.")
    if wbar < 1.3:
        synop.append("Ascendencias débiles.")
    if gust_max is not None and gust_max >= 26:
        gf = f" (factor {gust_factor:.1f})" if gust_factor and gust_factor >= 1.15 else ""
        synop.append(f"Rachas en superficie hasta {round(gust_max)} km/h hacia las {gust_hour:02d}:00{gf}.")

    # calidad del vuelo: sólo térmicas, banda de trabajo y viento en altura (los riesgos van aparte)
    score = 0
    score += 2 if wbar >= 2.2 else 1 if wbar >= 1.4 else 0
    score += 2 if band >= 900 else 1 if band >= 400 else 0
    score += 2 if wmean < 15 else 1 if wmean < 25 else 0
    quality = ("BUENA", "go") if score >= 5 else ("REGULAR", "cau") if score >= 3 else ("BAJA", "no")

    # desde qué hora aparece cada riesgo (primera hora 8–21 que alcanza el umbral de su nivel)
    def first_hour(cond):
        return next((int(t[k][11:13]) for k in di if cond(k)), None)
    val = lambda key, k: h[key][k] or 0
    pp_at = lambda k: (h.get("precipitation_probability") or [None] * len(t))[k] or 0
    rain_t = first_hour(lambda k: val("precipitation", k) >= 0.1 or pp_at(k) >= (60 if rain[1] == "no" else 25))
    c_lim, l_lim = (300, -3) if overdev[1] == "no" else (120, -1)
    storm_t = first_hour(lambda k: val("cape", k) >= c_lim
                         or (h["lifted_index"][k] is not None and h["lifted_index"][k] <= l_lim)
                         or (overdev[1] == "cau" and val("cloud_cover_mid", k) >= 55))
    g_lim, w_lim = (38, 25) if surf[1] == "no" else (26, 16)
    wind_t = first_hour(lambda k: val("wind_gusts_10m", k) >= g_lim or val("wind_speed_10m", k) >= w_lim)
    risk = {"rain": (SEV[rain[1]], rain_t), "storm": (SEV[overdev[1]], storm_t),
            "wind": (SEV.get(surf[1], 1), wind_t)}
    shear = shear_analysis(h, i18, elev)

    return dict(skey=skey, name=name, note=note, elev_real=elev_real, elev_model=elev,
               mlabel=mlabel, top_src=top_src, cell_km=_km(lat, lon, d["latitude"], d["longitude"]), w=1.0,
               tmax=tmax, tmin=tmin, hour_tmax=hour_tmax, tmax_d=tmax_d, tmin_d=tmin_d, hour_hi=hour_hi, hour_lo=hour_lo, rh_lo=rh_lo, rh_hi=rh_hi,
               rh_mid=rh_mid, td_mid=td_mid, qnh=qnh, rows=rows, prof=prof,
               top_max=top_max, lcl_min=lcl_min, cumulus=cumulus, ceiling=ceiling, band=band, ceil_use=ceil_use,
               sunrise=sunrise, sunset=sunset,
               wbar=wbar, wmax=wmax, netto_bar=netto_bar, win=win, wmean=wmean,
               wpk=wpk, wpk_z=wpk_z, band_lo=band_lo, band_hi=band_hi,
               pen_ave=pen_ave, pen_max=pen_max, cape=cape, li=li, overdev=overdev,
               w10_bar=w10_bar, gust_max=gust_max, gust_hour=gust_hour, gust_factor=gust_factor, surf=surf,
               nubes=nubes, synop=synop, verdict=REC[max(sv for sv, _ in risk.values())], quality=quality, risk=risk, shear=shear, cape_day=cape_day,
               rain_day=rain_day, rain_fly=rain_fly, rain_hrs=rain_hrs, rain_prob=rain_prob, rain=rain,
               lapse=lapse, inv_z=inv_z, convective=convective,
               wtop=wtop, wtop_dir=wtop_dir, wtop_rate=wtop_rate, therm=therm)


# ---------- SVG ----------
def svg_chart(a):
    W, H = 380, 390
    ml, mr, mt, mb = 40, 10, 24, 34
    pw, ph = W - ml - mr, H - mt - mb
    hmin, hmax = 8, 20
    zmax = max(5000, math.ceil((a["top_max"] + 600) / 500) * 500)
    # el eje parte unos 300–500 m bajo el despegue (no desde 0): el terreno ocupa poco y el cielo, más
    zmin = max(0, math.floor((a["elev_real"] - 300) / 250) * 250)
    svg_chart.n = getattr(svg_chart, "n", 0) + 1
    cid = f"cp{svg_chart.n}"
    def X(hr): return ml + (hr - hmin) / (hmax - hmin) * pw
    def Y(z):  return mt + (1 - (z - zmin) / (zmax - zmin)) * ph
    prof = [p for p in a["prof"] if hmin <= p["h"] <= hmax]
    def path(key):
        return "M" + " L".join(f"{X(p['h']):.1f},{Y(p[key]):.1f}" for p in prof)
    ceil_pts = [(p["h"], min(p["top"], p["lcl"]) if a["cumulus"] else p["top"]) for p in prof]
    band = ""
    if ceil_pts:
        band = ("M" + " L".join(f"{X(hr):.1f},{Y(c):.1f}" for hr, c in ceil_pts)
                + " L" + " L".join(f"{X(hr):.1f},{Y(a['elev_real']):.1f}" for hr, _ in reversed(ceil_pts)) + " Z")
    p = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Curva térmica y nubosidad: altitud vs hora en {a["name"]}">']
    p.append(f'<defs><linearGradient id="sky{cid}" x1="0" y1="0" x2="0" y2="1">'
             '<stop offset="0" stop-color="var(--sky-hi)"/><stop offset="1" stop-color="var(--sky-lo)"/></linearGradient>'
             f'<clipPath id="{cid}"><rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" rx="12"/></clipPath></defs>')
    p.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="var(--ct-bg)"/>')
    axis = []     # rótulos de los ejes: van fuera de la zona recortada
    p.append(f'<g clip-path="url(#{cid})">')
    p.append(f'<rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="url(#sky{cid})"/>')

    half = pw / (hmax - hmin) / 2

    # --- campo continuo de nubosidad: cloud_cover del modelo en cada nivel de presión, a su altura ---
    def cc_at(ccol, z):
        if not ccol: return 0.0
        if z <= ccol[0][0]: return ccol[0][1]
        if z >= ccol[-1][0]: return ccol[-1][1]
        for (z0, c0), (z1, c1) in zip(ccol, ccol[1:]):
            if z0 <= z <= z1:
                f = (z - z0) / (z1 - z0) if z1 != z0 else 0
                return c0 + f * (c1 - c0)
        return 0.0
    def cc_op(cc):
        # 5 tramos de cobertura (10 / 25 / 50 / 75 / 90 %): más gris = más nube
        for lim, op in ((10, 0.0), (25, 0.14), (50, 0.28), (75, 0.46), (90, 0.64)):
            if cc < lim:
                return op
        return 0.82
    zstep = max(70, (zmax - zmin) / 42)
    for pt in prof:
        x0 = max(ml, X(pt["h"]) - half); x1 = min(ml + pw, X(pt["h"]) + half); w = x1 - x0
        cur, run0, z = None, float(zmin), float(zmin)
        while z <= zmax + zstep:
            op = cc_op(cc_at(pt["ccol"], min(z + zstep / 2, zmax)))
            if op != cur:
                if cur:
                    p.append(f'<rect x="{x0:.1f}" y="{Y(min(z, zmax)):.1f}" width="{w:.1f}" '
                             f'height="{Y(run0)-Y(min(z, zmax)):.1f}" fill="var(--cloud)" fill-opacity="{cur}"/>')
                cur, run0 = (op if op else None), z
            z += zstep
        # cirrus por encima de la escala del gráfico: franja fina arriba
        if pt["cl_hi"] >= 12:
            p.append(f'<rect x="{x0:.1f}" y="{mt}" width="{w:.1f}" height="13" '
                     f'fill="var(--cloud)" fill-opacity="{cc_op(pt["cl_hi"])}"/>')

    tick = 500 if zmax - zmin <= 3500 else 1000
    for z in range(int(math.ceil(zmin / tick) * tick), int(zmax) + 1, tick):
        p.append(f'<line x1="{ml}" y1="{Y(z):.1f}" x2="{ml+pw}" y2="{Y(z):.1f}" stroke="var(--grid)" stroke-width="1" stroke-dasharray="1.5 3"/>')
        axis.append(f'<text x="{ml-8}" y="{Y(z)+3:.1f}" text-anchor="end" class="ct">{z}</text>')
    for hr in range(8, 21, 2):
        p.append(f'<line x1="{X(hr):.1f}" y1="{mt}" x2="{X(hr):.1f}" y2="{mt+ph}" stroke="var(--grid)" stroke-width="1" stroke-dasharray="1.5 3"/>')
        axis.append(f'<text x="{X(hr):.1f}" y="{H-18}" text-anchor="middle" class="ct">{hr:02d}</text>')
    p.append(f'<rect x="{ml}" y="{Y(a["elev_real"]):.1f}" width="{pw}" height="{mt+ph-Y(a["elev_real"]):.1f}" fill="var(--terrain)"/>')
    p.append(f'<line x1="{ml}" y1="{Y(a["elev_real"]):.1f}" x2="{ml+pw}" y2="{Y(a["elev_real"]):.1f}" stroke="var(--terrain-edge)" stroke-width="1.5"/>')
    if band:
        p.append(f'<path d="{band}" fill="var(--band)"/>')
    p.append(f'<path d="{path("top")}" fill="none" stroke="var(--top-line)" stroke-width="2.5"/>')
    if a["cumulus"]:
        p.append(f'<path d="{path("lcl")}" fill="none" stroke="var(--lcl-line)" stroke-width="2" stroke-dasharray="5 4"/>')

    rot = a["shear"]["rot"]
    if rot and zmin < rot["z"] < zmax:
        yz = Y(rot["z"])
        p.append(f'<g class="shear"><line x1="{ml}" y1="{yz:.1f}" x2="{ml+pw}" y2="{yz:.1f}"/>'
                 f'<text x="{ml+pw-6}" y="{yz-5:.1f}" text-anchor="end">cizalla {round(rot["z"], -2):.0f} m</text></g>')

    # --- precipitación: barras azules desde el terreno hacia arriba ---
    pr_max = max((pt["pr"] for pt in prof), default=0)
    if pr_max >= 0.1:
        base_y = Y(a["elev_real"])
        pr_k = min(ph * 0.42, 60) / max(pr_max, 1.5)
        for pt in prof:
            if pt["pr"] and pt["pr"] >= 0.1:
                bh = min(pt["pr"] * pr_k, ph * 0.5)
                p.append(f'<rect x="{X(pt["h"])-2.2:.1f}" y="{base_y-bh:.1f}" width="4.4" height="{bh:.1f}" '
                         f'fill="var(--precip)"/>')
        lbl = f"lluvia {pr_max:.1f} mm/h máx"
        pw_ = len(lbl) * 5.9 + 28
        # la etiqueta va sobre la franja de terreno (bajo la línea del suelo); si es muy angosta, encima
        strip = mt + ph - base_y
        py = base_y + (strip - 20) / 2 if strip >= 26 else base_y - 30
        p.append(f'<g class="rain-pill"><rect x="{ml+6}" y="{py:.1f}" width="{pw_:.0f}" height="20" rx="10"/>'
                 f'<circle cx="{ml+18}" cy="{py+10:.1f}" r="3.3"/>'
                 f'<text x="{ml+26}" y="{py+13.8:.1f}">{lbl}</text></g>')

    p.append('</g>')
    p.extend(axis)
    p.append(f'<text x="{ml}" y="12" class="cl">Altitud m MSL</text>')
    p.append(f'<text x="{ml+pw}" y="12" text-anchor="end" class="cl">Nube: más tono = más cobertura</text>')
    p.append(f'<text x="{ml}" y="{H-3}" class="cl">Hora local</text>')
    p.append('</svg>')
    return "".join(p)


def esc(s): return html.escape(str(s))

# qué significa cada casilla y cómo se calcula — texto de los tooltips (i)
HELP = {
 "veredicto": "RECOMENDABLE / CON PRECAUCIÓN / POCO RECOMENDABLE según el riesgo de lluvia, sobredesarrollo "
   "y viento en despegue. La calidad (BUENA / REGULAR / BAJA) va aparte y suma por "
   "velocidad vertical (w*), por ancho de la banda de trabajo y por viento suave en cota.",
 "despegue": "Temperatura y humedad del aire a 2 m que el modelo pronostica para el día "
   "seleccionado: máxima / mínima, hora de la máxima, rango de humedad relativa y punto de rocío "
   "al mediodía. Referencia para vestimenta, densidad del aire y margen hasta la saturación.",
 "ventana": "Horas en que la capa límite convectiva supera ~350 m y la radiación solar basta "
   "para disparar térmicas (≳150 W/m²). Fuera de esa franja la ascendencia es marginal o nula.",
 "techo": "Altura máxima estimada de la térmica. Con GFS = altura de la capa límite del modelo; "
   "con ICON = método del índice térmico (adiabática seca desde la temperatura de superficie hasta "
   "cortar el perfil del entorno). Si hay cúmulos se recorta a la base de la nube.",
 "base": "Nivel de condensación por convección — fórmula de Espy: ≈122·(T−Td) m sobre el despegue, "
   "con T y punto de rocío de superficie. «Azul» = la base queda sobre el techo térmico: sin "
   "cúmulos que marquen la ascendencia.",
 "wstar": "w* (escala de velocidad convectiva) promediado en las horas centrales, estimado del "
   "flujo de calor sensible en superficie (derivado de la radiación) y de la profundidad de la "
   "capa límite. «Neto útil» ≈ 0,8·w* − 1 m/s descuenta la tasa de caída del parapente y la "
   "ineficiencia al centrar la térmica.",
 "sup": "Viento medio y racha máxima a 10 m del suelo (campo wind_gusts_10m del modelo) entre las "
   "10 y las 19 h. El factor de racha es racha ÷ media. SUAVE / MODERADO / FUERTE según umbrales "
   "de racha de 26 y 38 km/h (o de media de 16 y 25 km/h).",
 "cota": "Viento del modelo a las 14:00 local dentro de la banda volable —del despegue al techo "
   "estimado, muestreado cada ~300 m e interpolado de los niveles de presión por su altura "
   "geopotencial. El primer número es el promedio de esa banda; el segundo, el máximo, con la "
   "altura donde ocurre. Es el viento que realmente enfrentas volando; determina la penetración.",
 "pen": "Capacidad de avanzar contra el viento. Ambos valores se calculan en la misma banda "
   "volable (despegue → techo): MEDIA = promedio del viento en esa banda, MÁX = el peor tramo. "
   "BUENA <15 · REGULAR 15–25 · MARGINAL 25–35 · MALA >35 km/h. Con parapente, penetrar contra "
   ">30–35 km/h deja poco avance real.",
 "over": "Riesgo de que los cúmulos crezcan a cumulonimbos. ALTO / MODERADO / BAJO según el CAPE "
   "del día, el índice de levantamiento (LI, sólo GFS) y la nubosidad media. Con ICON el LI no "
   "está disponible: se evalúa con CAPE y nubes.",
}

def ttmark(text):
    if not text:
        return ""
    return ('<button type="button" class="tt" aria-label="Qué significa y cómo se calcula">'
            '<span class="tt-i" aria-hidden="true">i</span>'
            f'<span class="tt-box" role="tooltip">{esc(text)}</span></button>')

def tile(label, value, sub="", sev=None, help=""):
    cls = f' data-sev="{sev}"' if sev else ""
    s = f'<div class="tile-s">{esc(sub)}</div>' if sub else ""
    return (f'<div class="tile"{cls}><div class="tile-l">{esc(label)}{ttmark(help)}</div>'
            f'<div class="tile-v">{value}</div>{s}</div>')

def render_site(a, i, j, m):
    v, vs = a["verdict"]
    win = f'{a["win"][0]:02d}:00–{a["win"][1]:02d}:00' if a["win"] else "sin ventana"
    base_txt = f'{round(a["lcl_min"], -1):.0f} m' if a["cumulus"] else "azul"
    t_techo = tile("Techo estimado", f'{round(a["ceiling"], -1):.0f} m', f'≈ +{round(a["ceiling"]-a["elev_real"]):.0f} m s/ despegue ({a["top_src"]})', help=HELP["techo"])
    t_ventana = tile("Ventana térmica", win, "capa límite ≥ 350 m y radiación suficiente", help=HELP["ventana"])
    t_despegue = tile("En el despegue",
             f'{a["tmax"]:.0f}<i>/</i>{a["tmin"]:.0f}<span class="u">°C</span>',
             f'máx {a["hour_tmax"]:02d}h · HR {a["rh_lo"]:.0f}–{a["rh_hi"]:.0f}% · rocío {a["td_mid"]:.0f}°',
             help=HELP["despegue"])
    t_sup = tile("Viento superficie",
             (f'{round(a["w10_bar"])}<i>/</i>{round(a["gust_max"])}<span class="u">km/h</span>' if a["gust_max"] is not None
              else 'n/d'),
             ((f'media / racha máx {a["gust_hour"]:02d}h'
               + (f' · factor {a["gust_factor"]:.1f}' if a["gust_factor"] and a["gust_factor"] >= 1.15 else '')
               + (f' · {a["surf"][2]}' if a["surf"][2] else ''))
              if a["gust_max"] is not None else a["surf"][2]),
             a["surf"][1], help=HELP["sup"])
    t_wstar = tile("Velocidad vertical", f'{a["wbar"]:.1f}<span class="u">m/s</span>', f'máx ~{a["wmax"]:.1f} · neto útil ~{a["netto_bar"]:.1f} m/s', help=HELP["wstar"])
    t_base = tile("Base de nube", base_txt, "cúmulos de buen tiempo" if a["cumulus"] else "sin cúmulos que marquen la térmica", help=HELP["base"])
    t_cota = tile("Viento en la banda", f'{round(a["wmean"])}<i>/</i>{round(a["wpk"])}<span class="u">km/h</span>',
                  f'medio / máx entre {a["band_lo"]:.0f} y {a["band_hi"]:.0f} m MSL (despegue → techo) · pico a ~{round(a["wpk_z"], -2):.0f} m',
                  help=HELP["cota"])
    t_veredicto = tile("Recomendación", f'<span class="rec">{esc(v)}</span>', a["note"], vs, help=HELP["veredicto"])
    tiles = "".join([t_techo, t_ventana, t_despegue, t_sup, t_wstar, t_base, t_cota, t_veredicto])
    trow = "".join(
        f'<tr><td class="alt">{r["alt"]} <i>({r["hpa"]})</i></td>'
        f'<td class="dir">{wind_arrow(r["wd"])}{r["dir"]}</td>'
        f'<td class="w w{r["wsev"]}">{r["kmh"]}</td>'
        f'<td class="tp{" neg" if r["neg"] else ""}">{r["temp"]}</td></tr>'
        for r in reversed(a["rows"]))          # suelo abajo: mayor altura arriba
    synop = "".join(f"<li>{esc(s)}</li>" for s in a["synop"])
    od_w, od_s, od_t = a["overdev"]
    pa_w, pa_s = a["pen_ave"]; px_w, px_s = a["pen_max"]
    li_txt = "n/d" if a["li"] is None else f'{a["li"]}'
    hidden = "" if (i == DEF and j == 0 and m == 0) else " hidden"
    wnote = (f'<p class="wnote">Peso en la apreciación: <b>{round(a["w"] * 100)} %</b> · celda de {esc(a["mlabel"])} '
             f'a {a["cell_km"]:.1f} km del despegue (más cerca, más peso)</p>')
    return f'''<section class="site" id="site-{i}-{j}-{m}"{hidden}>
  {wnote}
  <div class="tiles">{tiles}</div>
  <div class="popbtns">
    <button type="button" data-pop="chart">Curva térmica</button>
    <button type="button" data-pop="wind">Viento y temperatura por altura</button>
  </div>
  <template data-tpl="chart">
    <figure class="chart">
      <figcaption>Curva térmica — banda de trabajo (despegue → techo), hora local · modelo {esc(a["mlabel"])}</figcaption>
      {svg_chart(a)}
      <div class="legend">
        <span><i class="sw-band"></i>banda útil</span>
        <span><i class="sw-top"></i>tope de convección</span>
        {'<span><i class="sw-lcl"></i>base de cúmulos</span>' if a["cumulus"] else ''}
        <span class="cc-key">nubosidad <i style="opacity:.14"></i><i style="opacity:.28"></i><i style="opacity:.46"></i><i style="opacity:.64"></i><i style="opacity:.82"></i> 10→100 %</span>
        <span><i class="sw-precip"></i>lluvia</span>
        {'<span><i class="sw-shear"></i>cizalla</span>' if a["shear"]["rot"] else ''}
      </div>
    </figure>
  </template>
  <template data-tpl="wind">
      <div class="panel">
        <h4>Viento y temperatura pronosticados · 14:00 local (17 UTC)</h4>
        <table class="wt">
          <thead><tr><th>Altitud<br><span>m MSL · hPa</span></th><th>Dirección<br><span>de dónde · ➜ hacia</span></th><th>Viento<br><span>km/h</span></th><th>Temp<br><span>°C</span></th></tr></thead>
          <tbody>{trow}</tbody>
        </table>
        <p class="fine">QNH {a["qnh"]} hPa · T.máx {a["tmax"]:.0f}°C a las {a["hour_tmax"]:02d}:00 · despegue ≈ {a["elev_real"]} m (DEM del modelo {a["elev_model"]:.0f} m) · viento: más naranja = más fuerte · temp subrayada = bajo 0 °C</p>
      </div>
  </template>
</section>'''


ICONS = {
 "rain":  '<path d="M12 3c3.5 4.6 6 8 6 11a6 6 0 0 1-12 0c0-3 2.5-6.4 6-11z"/>',
 "storm": '<path d="M7 15a5 5 0 1 1 1.2-9.9A6 6 0 0 1 19.5 8 3.6 3.6 0 0 1 18 15"/><path d="M13 12l-3 5h4l-3 5"/>',
 "wind":  '<path d="M3 8h11a3 3 0 1 0-3-3"/><path d="M3 12h16a3 3 0 1 1-3 3"/><path d="M3 16h7"/>',
 "top":   '<path d="M4 4h16"/><path d="M12 20V8"/><path d="M7.5 12.5 12 8l4.5 4.5"/>',
 "therm": '<path d="M12 21c-4-3-4-6 0-9s4-6 0-9"/><path d="M7 19c-2.5-2-2.5-4 0-6"/><path d="M17 19c2.5-2 2.5-4 0-6"/>',
 "shear": '<path d="M4 7h13l-3-3M17 7l-3 3"/><path d="M20 17H7l3-3M7 17l3 3"/>',
 "temp":  '<path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0z"/><path d="M12 9v8"/>',
 "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
}

def ico(k):
    return (f'<svg class="ap-ic" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" '
            f'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">{ICONS[k]}</svg>')

def ap_row(icon, label, value, chip, text, extra=""):
    w, sev = chip
    return (f'<div class="ap-row" data-sev="{sev}">{ico(icon)}'
            f'<div class="ap-l">{esc(label)}</div>'
            f'<div class="ap-v">{value}</div>'
            f'<span class="ap-chip" data-sev="{sev}">{esc(w)}</span>'
            f'<p class="ap-t">{text}</p>{extra}</div>')

def set_weights(models):
    """Peso de cada modelo ∝ 1 / distancia de su celda al despegue (mínimo 1 km), normalizado a 1."""
    inv = [1.0 / max(a["cell_km"], 1.0) for a in models]
    tot = sum(inv)
    for a, x in zip(models, inv):
        a["w"] = x / tot

def pcts(models):
    """Porcentajes enteros que suman 100."""
    p = [round(a["w"] * 100) for a in models]
    p[p.index(max(p))] += 100 - sum(p)
    return p

def wavg(models, key):
    ms = [a for a in models if a[key] is not None]
    tw = sum(a["w"] for a in ms)
    return sum(a["w"] * a[key] for a in ms) / tw if ms else None

def wpick(models, get, num=lambda a: 0):
    """Modelo que decide un chip: se redondea la severidad ponderada; si ningún modelo cae en ese nivel
    (p. ej. volable vs poco volable), manda el más prudente. A igual nivel, el de mayor peso."""
    sev = lambda a: SEV.get(get(a)[1], 0)
    tgt = math.floor(sum(a["w"] * sev(a) for a in models) + 0.5)
    return min(models, key=lambda a: (abs(sev(a) - tgt), -sev(a), -num(a), -a["w"]))

def wwin(models):
    """Ventana ponderada: horas de inicio y término promediadas con el peso de cada modelo."""
    wins = [a["win"] for a in models]
    if not all(wins):
        return 0, 0
    return (round(sum(a["w"] * a["win"][0] for a in models)),
            round(sum(a["w"] * a["win"][1] for a in models)))

def risk_of(models, key):
    """Un riesgo combinado. «Probable» (nivel 2) si lo ven en alto modelos con al menos la mitad del peso;
    «posible» (nivel 1) si lo ve en alto sólo un modelo minoritario o la severidad ponderada llega a media.
    Devuelve (nivel, hora de inicio, etiquetas de los modelos que lo ven)."""
    p_high = sum(a["w"] for a in models if a["risk"][key][0] == 2)
    q = sum(a["w"] * a["risk"][key][0] for a in models)
    level = 2 if p_high >= 0.5 else 1 if (p_high > 0 or q >= 0.5) else 0
    if not level:
        return 0, None, []
    top = max(a["risk"][key][0] for a in models)
    seen = [a for a in models if a["risk"][key][0] == top]
    hour = max(seen, key=lambda a: a["w"])["risk"][key][1]
    return level, hour, ([a["mlabel"] for a in seen] if len(seen) < len(models) else [])

def assess(models):
    """¿Es recomendable volar? Riesgos de lluvia, tormentas y viento en despegue con su hora de inicio."""
    risks = {k: risk_of(models, k) for k in ("rain", "storm", "wind")}
    level = max(r[0] for r in risks.values())
    msgs = []
    for key, (lv, hour, who) in risks.items():
        if not lv:
            continue
        word = "probable" if lv == 2 else "posible"
        name = {"rain": "lluvia", "storm": "sobredesarrollo",
                "wind": "viento fuerte en despegue" if lv == 2 or any(a["risk"]["wind"][0] == 2 for a in models)
                        else "viento moderado en despegue"}[key]
        msgs.append(f"{word} {name}" + (f" desde las {hour:02d} h" if hour is not None else ""))
    msg = " · ".join(msgs) if msgs else "sin riesgo de lluvia, tormentas ni viento fuerte"
    return risks, REC[level], msg[0].upper() + msg[1:]

def predictability(models, j):
    """Índice 0–100 de predictibilidad: cuánto coinciden los dos modelos, descontado por la anticipación.
    Mide acuerdo entre modelos, no acierto verificado."""
    a, b = models[0], models[1]
    dprob = abs(a["rain_prob"] - b["rain_prob"]) / 60 if None not in (a["rain_prob"], b["rain_prob"]) else 0
    dgust = abs(a["gust_max"] - b["gust_max"]) / 25 if None not in (a["gust_max"], b["gust_max"]) else 0.5
    ua, ub = _uv(a["wtop"], a["wtop_dir"]), _uv(b["wtop"], b["wtop_dir"])
    comps = [("lluvia", .25, max(abs(a["rain_day"] - b["rain_day"]) / 5, dprob)),
             ("viento en superficie", .20, dgust),
             ("viento en altura", .20, math.hypot(ua[0] - ub[0], ua[1] - ub[1]) / 25),
             ("techo", .15, abs(a["ceiling"] - b["ceiling"]) / 800),
             ("térmicas", .10, abs(a["wbar"] - b["wbar"]) / 1.2),
             ("tormentas", .10, abs(SEV[a["overdev"][1]] - SEV[b["overdev"][1]]) / 2)]
    score = sum(w * (1 - min(d, 1)) for _, w, d in comps)
    idx = round(100 * score * (1.0, 0.9, 0.8)[min(j, 2)])
    name, _, d = max(comps, key=lambda c: c[1] * min(c[2], 1))
    cat = ("ALTA", "go") if idx >= 70 else ("MEDIA", "cau") if idx >= 50 else ("BAJA", "no")
    return idx, cat, (name if d >= 0.35 else None)

PRED_HELP = ("Cuánto coinciden GFS e ICON en lluvia (25 %), viento en superficie (20 %), viento en altura (20 %), "
             "techo (15 %), térmicas (10 %) y tormentas (10 %), con un descuento de 10 % por cada día de "
             "anticipación. ALTA desde 70 %, MEDIA desde 50 %. Mide acuerdo entre modelos, no aciertos "
             "comprobados: los dos pueden equivocarse a la vez.")

def render_appr(models, i, j, daylabel):
    """Una sola apreciación con todos los modelos, ponderados por la cercanía de su celda al despegue:
    cifras = promedio ponderado; chips y veredicto = el nivel que resulta de la severidad ponderada."""
    worst = lambda get, num=lambda a: 0: wpick(models, get, num)
    avg = lambda key: wavg(models, key)
    def each(fmt):
        return " · ".join(f'{a["mlabel"]} {fmt(a)}' for a in models)
    mpct = dict(zip([a["mlabel"] for a in models], pcts(models)))
    def kmodels(fmt):
        return f' <span class="ap-k">{esc(each(fmt))}</span>'

    risks, (v, vs), msg = assess(models)
    def rtext(key, what, none):
        """Texto objetivo de un riesgo: nivel, hora de inicio y qué modelo lo ve si no son todos."""
        lv, hour, who = risks[key]
        if not lv:
            return none
        return (f'{"Probable" if lv == 2 else "Posible"} {what}' + (f' desde las {hour:02d} h' if hour is not None else '')
                + (f' (lo ve {" y ".join(who)})' if who else '') + '.')
    rain_chip = (("SIN LLUVIA", "go"), ("POSIBLE", "cau"), ("PROBABLE", "no"))[risks["rain"][0]]
    storm_chip = (("BAJO", "go"), ("POSIBLE", "cau"), ("PROBABLE", "no"))[risks["storm"][0]]
    wlv = risks["wind"][0]
    any_strong = any(a["risk"]["wind"][0] == 2 for a in models)
    wind_chip = (("SUAVE", "go"), ("POSIBLE FUERTE" if any_strong else "MODERADO", "cau"), ("FUERTE", "no"))[wlv]
    idx, pcat, pdiff = predictability(models, j)
    agree = ("Coinciden en el veredicto" if len({a["verdict"][0] for a in models}) == 1
             else each(lambda a: a["verdict"][0].lower()))
    # 1 · lluvia
    prob = avg("rain_prob")
    mm = avg("rain_day")
    if prob is not None:
        rv = f'{prob:.0f}<span class="u">%</span>'
        rt = f'Probabilidad máx. 10–19 h (ponderada) · ~{mm:.1f} mm en el día'
    else:
        rv = f'{mm:.1f}<span class="u">mm</span>'
        rt = 'Total del día (sin dato de probabilidad)'
    hrs = round(avg("rain_hrs"))
    if hrs:
        rt += f' · hasta {hrs} h con lluvia en la franja de vuelo'
    rt = esc(rtext("rain", "lluvia", "Sin lluvia relevante.")) + " " + rt
    rt += kmodels(lambda a: (f'{a["rain_prob"]:.0f}% / ' if a["rain_prob"] is not None else "") + f'{a["rain_day"]:.1f} mm')
    # 2 · tormentas
    sv = f'{avg("cape_day"):.0f}<span class="u">J/kg</span>'
    li = next((a["li"] for a in models if a["li"] is not None), None)
    st = esc(rtext("storm", "sobredesarrollo", "Sin señales de sobredesarrollo.")) + kmodels(lambda a: f'CAPE {a["cape_day"]:.0f}') + (
        "" if li is None else f' <span class="ap-k">LI {li:.1f}</span>')
    # estabilidad del aire (14 h)
    lapse, schip, inv_z = air_state(models)
    ev = f'{lapse:.1f}<span class="u">°C/km</span>'
    et = STAB_TXT[schip[0]]
    if inv_z is not None:
        et += f' Inversión a ~{round(inv_z, -2):.0f} m: frena las térmicas a esa altura.'
    et += ' Enfriamiento por km de altura, en 1500 m desde el despegue (14 h).'
    et += kmodels(lambda a: f'{a["lapse"]:.1f}' + ("" if a["inv_z"] is None else f' inv. {round(a["inv_z"], -2):.0f} m'))
    # 3 · viento en despegue
    gm = [a for a in models if a["gust_max"] is not None]
    if gm:
        g = max(gm, key=lambda a: a["w"])
        wv = f'{round(avg("w10_bar"))}<i>/</i>{round(avg("gust_max"))}<span class="u">km/h</span>'
        wt = f'Media / racha máx ({g["gust_hour"]:02d} h) a 10 m'
        if wlv:
            wt = esc(rtext("wind", "viento fuerte" if any_strong else "viento moderado", "")) + " " + wt
        wt += kmodels(lambda a: "sin rachas" if a["gust_max"] is None else f'{round(a["w10_bar"])}/{round(a["gust_max"])}')
    else:
        wv, wt = "n/d", "El modelo no entrega rachas"
    # viento en el tope de la térmica
    tm = wpick(models, lambda a: a["wtop_rate"], lambda a: a["wtop"])
    tv = f'{wind_arrow(tm["wtop_dir"])}{round(avg("wtop"))}<span class="u">km/h</span>'
    tt = f'Del {deg_to_card(tm["wtop_dir"])} a ~{round(tm["ceiling"], -2):.0f} m (14 h)'
    tt += kmodels(lambda a: f'{round(a["wtop"])} del {deg_to_card(a["wtop_dir"])}')
    # 4 · techo
    ceil, band = avg("ceiling"), avg("band")
    cv = f'{round(ceil, -1):.0f}<span class="u">m</span>'
    cu = [a for a in models if a["cumulus"]]
    nub = f'cúmulos, base ~{round(min(a["lcl_min"] for a in cu), -1):.0f} m' if cu else 'térmica azul'
    ct = f'Promedio ponderado · +{round(band, -1):.0f} m sobre el despegue · {nub}'
    use = avg("ceil_use")
    ct += (f' · útil ~{round(use, -1):.0f} m (donde la térmica aún llega a {USE_W:g} m/s)'
           if use > models[0]["elev_real"] + 100 else f' · sin techo útil: la térmica no llega a {USE_W:g} m/s')
    ct += kmodels(lambda a: f'{round(a["ceiling"], -1):.0f} m')
    cchip = ("ALTO", "go") if band >= 900 else ("MEDIO", "cau") if band >= 400 else ("BAJO", "no")
    # 5 · intensidad
    wbar = avg("wbar")
    therm = ("FUERTE", "go") if wbar >= 2.2 else ("MODERADA", "go") if wbar >= 1.4 else ("DÉBIL", "cau") if wbar >= 0.8 else ("MUY DÉBIL", "no")
    iv = f'{wbar:.1f}<span class="u">m/s</span>'
    it = f'Promedio ponderado, horas centrales · máx ~{avg("wmax"):.1f} · neto útil ~{avg("netto_bar"):.1f} m/s'
    it += kmodels(lambda a: f'{a["wbar"]:.1f}')
    # 6 · ventana: franja en que coinciden los modelos
    wins = [a["win"] for a in models]
    h0, h1 = wwin(models)
    por_modelo = kmodels(lambda a: f'{a["win"][0]:02d}–{a["win"][1]:02d} h' if a["win"] else "sin ventana")
    bar = ""
    if h1 > h0:
        dur = h1 - h0
        wnv = f'{h0:02d}<i>–</i>{h1:02d}<span class="u">h</span>'
        wnt = f'{dur} h de térmica (ventana ponderada de los modelos)' + por_modelo
        wchip = ("AMPLIA", "go") if dur >= 6 else ("CORTA", "cau") if dur >= 3 else ("MÍNIMA", "no")
        lo, hi = 8, 21
        bar = (f'<div class="ap-win"><span style="left:{(h0-lo)/(hi-lo)*100:.1f}%;'
               f'width:{dur/(hi-lo)*100:.1f}%"></span>'
               + "".join(f'<b style="left:{(x-lo)/(hi-lo)*100:.1f}%">{x}</b>' for x in (9, 12, 15, 18)) + '</div>')
    elif any(wins):
        wnv, wnt, wchip = "—", "Los modelos no coinciden en una franja" + por_modelo, ("DUDOSA", "cau")
    else:
        wnv, wnt, wchip = "—", "Sin ventana térmica", ("SIN VENTANA", "no")
    # cizalla: giro sur → norte si lo ven modelos con al menos la mitad del peso; si no, la capa más marcada
    rot = [a for a in models if a["shear"]["rot"]]
    wrot = sum(a["w"] for a in rot)
    if wrot >= 0.5:
        z = sum(a["w"] * a["shear"]["rot"]["z"] for a in rot) / wrot
        delta = sum(a["w"] * a["shear"]["rot"]["delta"] for a in rot) / wrot
        ref = max(rot, key=lambda a: a["w"])["shear"]["rot"]
        lead = "Giro de sur a norte"
    else:
        ref = max(models, key=lambda a: a["w"])["shear"]["max"]
        z, delta = ref["z"], ref["delta"]
        lead = "Sin giro sur → norte; capa con más cambio de viento"
    hv = f'{round(z, -2):.0f}<span class="u">m</span>'
    side = lambda x: f'{deg_to_card(x[1])} {round(x[0])} km/h'
    ht = (f'{lead} (14 h) · abajo {side(ref["below"])}, arriba {side(ref["above"])} · '
          f'diferencia de {round(delta)} km/h en 600 m')
    ht += kmodels(lambda a: (f'{round(a["shear"]["rot"]["z"], -2):.0f} m ({round(a["shear"]["rot"]["delta"])} km/h)'
                             if a["shear"]["rot"] else "sin giro"))
    # 4 · temperatura del día (máxima / mínima, 24 h)
    tx, tn = avg("tmax_d"), avg("tmin_d")
    tg = max(models, key=lambda a: a["w"])
    temp_chip = (("FRÍO", "cau") if tx < 10 else ("FRESCO", "go") if tx < 18 else ("TEMPLADO", "go") if tx < 28
                 else ("CÁLIDO", "go") if tx < 33 else ("CALUROSO", "cau"))
    tv_ = f'{tx:.0f}<i>/</i>{tn:.0f}<span class="u">°C</span>'
    tt_ = f'Máxima a las {tg["hour_hi"]:02d} h · mínima a las {tg["hour_lo"]:02d} h (ponderado)'
    tt_ += kmodels(lambda a: f'{a["tmax_d"]:.0f}/{a["tmin_d"]:.0f} °C')
    first = "".join([
        ap_row("rain", "Lluvia", rv, rain_chip, rt),
        ap_row("storm", "Tormentas", sv, storm_chip, st),
        ap_row("therm", "Estabilidad del aire", ev, schip, et),
        ap_row("wind", "Viento en despegue", wv, wind_chip, wt),
        ap_row("temp", "Temperatura máx / mín", tv_, temp_chip, tt_),
    ])
    second = "".join([
        ap_row("top", "Techo del día", cv, cchip, ct),
        ap_row("therm", "Intensidad de térmicas", iv, therm, it),
        ap_row("wind", "Viento en tope de térmica", tv, tm["wtop_rate"], tt),
        ap_row("shear", "Cizalla", hv, shear_cat(delta), ht),
        ap_row("clock", "Ventana de vuelo", wnv, wchip, wnt, bar),
    ])
    syns = {}
    for a in models:
        if a["synop"]:
            syns.setdefault(a["synop"][0], []).append(a["mlabel"])
    syn = " ".join(esc(t) if len(syns) == 1 else f'{esc("/".join(ms))}: {esc(t)}' for t, ms in syns.items())
    qw, qs = wpick(models, lambda a: a["quality"])["quality"]
    quality = f'<div class="ap-grid">{second}</div><p class="ap-syn">{syn}</p>'
    if vs == "no":
        quality = (f'<details class="ap-more"><summary><span>2 · Calidad del vuelo</span>'
                   f'<small>oculta: no es recomendable volar</small></summary>{quality}</details>')
    else:
        quality = (f'<div class="ap-sec"><h4>2 · Calidad del vuelo</h4>'
                   f'<span class="ap-chip" data-sev="{qs}">{qw}</span></div>{quality}')
    hidden = "" if (i == DEF and j == 0) else " hidden"
    mlabels = " + ".join(f'{a["mlabel"]} {mpct[a["mlabel"]]} %' for a in models)
    pnote = f'Difieren en {pdiff}' if pdiff else 'Sin diferencias grandes'
    return (f'<section class="ap" id="ap-{i}-{j}"{hidden}>'
            f'<div class="ap-top"><header class="ap-h"><div><div class="ap-eye">Apreciación del día</div>'
            f'<h3>{esc(models[0]["name"])} · {esc(daylabel)} <small>{esc(mlabels)}</small></h3>'
            f'<div class="ap-ver" data-sev="{vs}">{esc(v)}</div>'
            f'<p class="ap-msg" data-sev="{vs}">{esc(msg)}</p></div></header><div class="ap-side">'
            f'<div class="pred" data-sev="{pcat[1]}"><div class="pred-l">Predictibilidad {ttmark(PRED_HELP)}'
            f'<span class="ap-chip" data-sev="{pcat[1]}">{pcat[0]}</span></div>'
            f'<b>{idx}<span>%</span></b><div class="pred-bar"><i style="width:{idx}%"></i></div>'
            f'</div><p class="pred-note">{esc(pnote)}.<br>{esc(agree)}.</p></div></div>'
            f'<div class="ap-sec"><h4>1 · Condiciones de Vuelo Básicas</h4></div>'
            f'<div class="ap-grid">{first}</div>'
            f'{quality}</section>')


MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
WD = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def week_days(skey):
    f = DATA / f"week_{skey}.json"
    if not f.exists():
        return None
    h = json.loads(f.read_text())["hourly"]
    days = {}
    for k, t in enumerate(h["time"]):
        days.setdefault(t[:10], []).append((int(t[11:13]), k))
    out = []
    for d, hs in sorted(days.items()):
        if len(hs) < 20 or d < DAYS[0]:
            continue
        def g(key, rng=None):
            return [h[key][k] for hr, k in hs if (rng is None or rng[0] <= hr <= rng[1]) and h[key][k] is not None]
        day = g("temperature_2m"); cl = g("cloud_cover", (10, 19)); ws = g("wind_speed_10m", (10, 19))
        gs = g("wind_gusts_10m", (10, 19)); wd = g("wind_direction_10m", (10, 19)); pr = g("precipitation")
        sx = sum(math.sin(math.radians(a)) * w for a, w in zip(wd, ws)); cx = sum(math.cos(math.radians(a)) * w for a, w in zip(wd, ws))
        out.append(dict(date=datetime.date.fromisoformat(d), tmax=max(day), tmin=min(day),
                        cloud=sum(cl) / len(cl), rain=sum(pr), rain_h=sum(1 for x in pr if x >= 0.1),
                        wind=sum(ws) / len(ws), gust=max(gs), wdir=(math.degrees(math.atan2(sx, cx)) % 360)))
    return out[:7]


def wk_ico(cls):
    """Ícono que identifica cada fila de la semana (y la leyenda): nube, gota, viento, termómetro."""
    path = {"cd": UI_ICONS["cloudy"], "rn": ICONS["rain"], "wn": ICONS["wind"], "tm": ICONS["temp"]}[cls]
    return f'<svg class="wk-ic {cls}" viewBox="0 0 24 24" aria-hidden="true">{path}</svg>'


def _ticks(frac, n=10, cls=""):
    """n marcas; las primeras frac·n encendidas (la última parcial por opacidad)."""
    lit = max(0.0, min(1.0, frac)) * n
    out = []
    for k in range(n):
        v = max(0.0, min(1.0, lit - k))
        out.append(f'<i style="--o:{v:.2f}"></i>')
    return f'<span class="tk {cls}">{wk_ico(cls)}{"".join(out)}</span>'


def week_models(site, dates):
    """Análisis de ambos modelos para cada fecha que los datos cubren: {fecha: [gfs, icon]}."""
    out = {}
    for d in dates:
        try:
            ms = [analyse(site, d, m) for m in MODELS]
        except (ValueError, TypeError, KeyError, IndexError):   # el modelo no cubre ese día completo
            print("  sin análisis para", site[0], d)
            continue
        set_weights(ms)
        out[d] = ms
    return out


def forecast_record(skey, date, j, ms):
    """Lo que la app pronosticó para un sitio y un día, para contrastarlo después con las encuestas."""
    risks, verdict, msg = assess(ms)

    def r(x):
        return None if x is None else round(x, 2)
    mods = {a["mlabel"]: {
        "peso": r(a["w"]), "veredicto": a["verdict"][0], "techo_m": r(a["ceiling"]), "base_nube_m": r(a["lcl_min"]),
        "termicas_ms": r(a["wbar"]), "termicas_max_ms": r(a["wmax"]), "viento_superficie_kmh": r(a["w10_bar"]),
        "rachas_kmh": r(a["gust_max"]), "viento_banda_kmh": r(a["wmean"]), "viento_tope_kmh": r(a["wtop"]),
        "viento_tope_dir": r(a["wtop_dir"]), "lluvia_mm": r(a["rain_day"]), "cape": r(a["cape_day"]),
        "sobredesarrollo": a["overdev"][0], "calidad": a["quality"][0], "cizalla": a["shear"],
        "altura": [[x["alt"], r(x["wd"]), r(x["kmh_val"])] for x in a["rows"]],
    } for a in ms}
    return {"sitio": skey, "fecha": date, "veredicto": verdict[0], "mensaje": msg,
            "riesgo": {"lluvia": risks["rain"][0], "sobredesarrollo": risks["storm"][0], "viento": risks["wind"][0]},
            "techo_m": r(wavg(ms, "ceiling")), "termicas_ms": r(wavg(ms, "wbar")),
            "temp_max_c": r(wavg(ms, "tmax_d")), "temp_min_c": r(wavg(ms, "tmin_d")),
            "viento_kmh": r(wavg(ms, "w10_bar")), "rachas_kmh": r(wavg(ms, "gust_max")), "viento_banda_kmh": r(wavg(ms, "wmean")),
            "predictibilidad": predictability(ms, j)[0], "modelos": mods}


def site_options(fmt):
    """<option> de los despegues agrupados por región (<optgroup>); fmt(i, sitio) arma cada opción."""
    out, last = [], None
    for i, s in enumerate(SITES):
        reg = REGION.get(s[0], "Región Metropolitana")
        if reg != last:
            out.append(("</optgroup>" if last else "") + f'<optgroup label="{reg}">')
            last = reg
        out.append(fmt(i, s))
    return "".join(out) + "</optgroup>"


def survey_html(record=()):
    """Encuesta sobre el pronóstico. Sólo en la web publicada (el Artifact no puede hacer envíos)."""
    def opts(name, pairs):
        return '<div class="opts">' + "".join(
            f'<label><input type="radio" name="{name}" value="{v}"><span>{t}</span></label>' for v, t in pairs) + '</div>'

    def q(title, body, extra="", fc=""):
        # fc: cifra del pronóstico de ese día (la completa app.js al elegir despegue y día)
        note = f'<p class="fc" data-fc="{fc}" hidden></p>' if fc else ""
        return f'<fieldset{extra}><legend>{title}</legend>{note}{body}</fieldset>'
    sites = site_options(lambda i, s: f'<option value="{s[0]}">{esc(s[1])} ({CODES[s[0]]})</option>')
    stars = "".join(f'<input type="radio" name="nota" value="{n}" id="nota{n}">'
                    f'<label for="nota{n}" aria-label="{n} de 5">★</label>' for n in (5, 4, 3, 2, 1))
    # respaldo sin conexión: lo que la propia página pronosticó (la encuesta prefiere el pronóstico guardado)
    fc = {f'{r_["fecha"]}|{r_["sitio"]}': {
        "veredicto": r_["veredicto"], "techo_m": r_["techo_m"], "termicas_ms": r_["termicas_ms"],
        "viento_kmh": r_["viento_kmh"], "rachas_kmh": r_["rachas_kmh"],
        "sobredesarrollo": r_["riesgo"]["sobredesarrollo"]} for r_ in record}
    fc_json = json.dumps(fc, ensure_ascii=False).replace("<", "\\u003c")
    return (f'<script type="application/json" id="fcData">{fc_json}</script>'
            f'<dialog class="sheetdlg enc" id="encDlg" aria-label="Califica el pronóstico" '
            f'data-url="{SUPABASE_URL}" data-key="{SUPABASE_KEY}">'
            '<div class="map-h"><div><b>Califica el pronóstico</b><span>anónimo · 30 segundos</span></div>'
            '<button type="button" data-close>Cerrar</button></div>'
            '<form class="card" novalidate>'
            f'<div class="enc-2"><label>Despegue<select name="sitio">{sites}</select></label>'
            '<label>Día<select name="fecha"></select></label></div>'
            + q("¿Volaste?", opts("volo", [("si", "Sí, volé"), ("no", "Fui y no se pudo")]))
            + q("Nota al pronóstico", f'<div class="stars">{stars}</div>', fc="nota")
            + '<p class="enc-hint">Comparado con lo que decía la app:</p>'
            + q("Techo", opts("techo", [("menor", "Más bajo"), ("igual", "Acertó"), ("mayor", "Más alto")]), " data-volo", "techo")
            + q("Térmicas", opts("termicas", [("menor", "Más débiles"), ("igual", "Acertó"), ("mayor", "Más fuertes")]), " data-volo", "termicas")
            + q("Viento", opts("viento", [("menor", "Menos"), ("igual", "Acertó"), ("mayor", "Más")]), fc="viento")
            + q("¿Hubo sobredesarrollo?", opts("sobredesarrollo", [("si", "Sí"), ("no", "No")]), fc="sobredesarrollo")
            + q("¿Algo que quieras contarnos? <i>(opcional)</i>",
                '<textarea name="comentario" rows="3" maxlength="500" aria-label="Comentario opcional" '
                'placeholder="Por ejemplo: el viento entró a las 15:00, o falta un despegue"></textarea>')
            + '<p class="enc-msg" role="status"></p><button type="submit" class="enc-send">Enviar</button></form></dialog>')


def html_week(days, good=(), ceil={}, therm={}):
    """Lista vertical (teléfono): por día, máx/mín, cuatro filas de marcas (nubes, lluvia, viento, temp. máx) viento medio, techo e intensidad de térmicas."""
    keys = "".join(f'<span>{wk_ico(c)}{t}</span>' for c, t in
                   (("cd", "nubes"), ("rn", "lluvia"), ("wn", "viento"), ("tm", "temp. máx")))
    rows = [f'<div class="wk-key">{keys}<span><span class="star">★</span>recomendable volar</span></div>']
    for i, d in enumerate(days):
        ang = (d["wdir"] + 180) % 360
        arrow = (f'<svg class="wa" viewBox="-6 -6 12 12" style="transform:rotate({ang:.0f}deg)" aria-hidden="true">'
                 f'<path d="M0,5 V-4 M-3,-1.5 L0,-5 L3,-1.5" fill="none" stroke="currentColor" stroke-width="1.3" '
                 f'stroke-linecap="round" stroke-linejoin="round"/></svg>')
        dry = "sin nubes" if d["cloud"] < 5 else "sin lluvia"   # nubosidad media 10–19 h
        rain = f'{d["rain"]:.1f} mm' if d["rain"] >= 0.2 else dry
        ok = d["date"].isoformat() in good
        z = ceil.get(d["date"].isoformat())
        tc = "—" if z is None else f"{round(z, -1):.0f} m"
        w = therm.get(d["date"].isoformat())
        tw = "—" if w is None else f"{w:.1f} m/s"
        star = ' <span class="star" role="img" aria-label="recomendable para volar">★</span>' if ok else ""
        rows.append(
            f'<div class="wk-r{" ok" if ok else ""}"><div class="wk-d">'
            f'<small>{"hoy" if i == 0 else WD[d["date"].weekday()]} {d["date"].day:02d}{star}</small>'
            f'<b>{d["tmax"]:.0f}°</b><em>{d["tmin"]:.0f}°</em></div>'
            f'<div class="wk-t" role="img" aria-label="nubes {d["cloud"]:.0f} %, lluvia {d["rain"]:.1f} mm, viento {d["wind"]:.0f} km/h, temperatura máxima {d["tmax"]:.0f} °C">'
            f'{_ticks(d["cloud"] / 100, cls="cd")}'
            f'{_ticks(math.sqrt(d["rain"] / 12) if d["rain"] >= 0.2 else 0, cls="rn")}'
            f'{_ticks(d["wind"] / 40, cls="wn")}'
            f'{_ticks(d["tmax"] / 40, cls="tm")}</div>'   # escala 0–40 °C: 4° por marca
            f'<div class="wk-w"><span class="wk-tc">techo <b>{tc}</b></span><span class="wk-th">térm. <b>{tw}</b></span><b>{arrow}{d["wind"]:.0f} km/h</b>{rain}</div></div>')
    return "".join(rows)


# ---------- meteograma de 3 días (altura × hora) ----------
MG_HOURS = range(8, 21)
MG_CW, MG_RH, MG_TOP, MG_GAP = 30, 28, 40, 6        # columna, fila, cabecera y separación entre días (px)
MG_W = len(DAYS) * (len(MG_HOURS) * MG_CW + MG_GAP) - MG_GAP
MG_BANDS = [(0.2, "#8f92d6"), (0.6, "#6f86e6"), (1.0, "#4aa3f0"), (1.4, "#2fc6ea"), (1.8, "#16dccb"), (2.2, "#4ee89a")]


def mg_levels(floor):
    """Alturas (m) de las 14 filas: finas cerca del suelo, gruesas arriba."""
    return [floor + d for d in (100, 300, 600, 900, 1200, 1500, 1800, 2200, 2600, 3000, 4000, 5000)] + [7500, 9500]


def barb_defs():
    """Banderines de viento en km/h (pluma = 10, media = 5, triángulo = 50), con las plumas del lado del hemisferio sur."""
    out = []
    for v in range(0, 205, 5):
        if v == 0:
            out.append('<g id="wb0" transform="scale(.68)"><circle r="3" fill="none"/></g>')
            continue
        d, fill, y, rest = "M0 8V-10", "", -10.0, v
        while rest >= 50:
            fill += f"M0 {y}L-8 {y + 1}L0 {y + 4}Z"; y += 4.5; rest -= 50
        while rest >= 10:
            d += f"M0 {y}l-7.5 -2.5"; y += 3; rest -= 10
        if rest:
            y += 3 if v == 5 else 0      # una media pluma sola va un poco más adentro
            d += f"M0 {y}l-4 -1.4"
        out.append(f'<g id="wb{v}" transform="scale(.68)"><path d="{d}" fill="none"/>' + (f'<path d="{fill}" fill="currentColor"/>' if fill else "") + "</g>")
    return f'<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>{"".join(out)}</defs></svg>'


def _smooth(pts):
    """Curva suave (Catmull-Rom) por los puntos; devuelve los tramos, sin el «M» inicial."""
    out = []
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 8, p1[1] + (p2[1] - p0[1]) / 8)
        c2 = (p2[0] - (p3[0] - p1[0]) / 8, p2[1] - (p3[1] - p1[1]) / 8)
        out.append(f"C{c1[0]:.0f} {c1[1]:.0f} {c2[0]:.0f} {c2[1]:.0f} {p2[0]:.0f} {p2[1]:.0f}")
    return "".join(out)


def mg_columns(skey, day, models):
    """Una columna por hora, con los dos modelos ponderados por cercanía."""
    srcs = []
    for a, md in zip(models, MODELS):
        d = load(md[0], skey)
        srcs.append((a, d["hourly"], d["elevation"], {p["h"]: p for p in a["prof"]}))
    cols = []
    for hr in MG_HOURS:
        ms = []
        for a, h, elev, prof in srcs:
            i = h["time"].index(f"{day}T{hr:02d}:00")
            wind = [(elev + 10, *_uv(h["wind_speed_10m"][i] or 0, h["wind_direction_10m"][i] or 0))]
            for L in LEVELS:
                gh, sp, wd = (h[f"{k}_{L}hPa"][i] for k in ("geopotential_height", "wind_speed", "wind_direction"))
                if gh is not None and sp is not None and gh > elev + 100:
                    wind.append((gh, *_uv(sp, wd)))
            wind.sort()
            ms.append((a["w"], sorted(wind), interp_profile(h, i, elev, h["temperature_2m"][i]), prof[hr], elev))
        avg = lambda f: sum(m[0] * f(m) for m in ms)
        cols.append({"h": hr, "ms": ms, "top": avg(lambda m: m[3]["top"]), "lcl": avg(lambda m: m[3]["lcl"]),
                     "wstar": avg(lambda m: m[3]["wstar"]), "elev": avg(lambda m: m[4])})
    return cols


def _lin(pts, z):
    """Interpolación lineal en una lista ordenada [(z, a, b...)]; fuera de rango, el extremo."""
    if z <= pts[0][0]:
        return pts[0][1:]
    for p, q in zip(pts, pts[1:]):
        if p[0] <= z <= q[0]:
            f = (z - p[0]) / (q[0] - p[0]) if q[0] != p[0] else 0
            return tuple(x + f * (y - x) for x, y in zip(p[1:], q[1:]))
    return pts[-1][1:]


def mg_wind(col, z):
    """(km/h, grados de donde viene) a la altura z."""
    u = v = sp = 0.0
    for w, wind, *_ in col["ms"]:
        a, b = _lin(wind, z)
        u += w * a; v += w * b; sp += w * math.hypot(a, b)
    return sp, _spd_dir(u, v)[1]


def mg_thermal(col, z):
    return therm_at(z, col["elev"], col["top"], col["wstar"])


def windgram(i, site, data, dates):
    skey, name, elev_real = site[0], site[1], site[4]
    days = [[data[(skey, d, m[0])] for m in MODELS] for d in DAYS]
    grid = [mg_columns(skey, d, ms) for d, ms in zip(DAYS, days)]
    floor = int(min(min(c["elev"] for c in grid[0]), elev_real) // 100 * 100)
    levels = mg_levels(floor)
    n = len(levels)
    plot_h = n * MG_RH
    bottom = MG_TOP + plot_h
    knots = [(floor, bottom)] + [(z, bottom - (k + 0.5) * MG_RH) for k, z in enumerate(levels)] + [(levels[-1] + 1000, MG_TOP)]
    y = lambda z: _lin(knots, z)[0]
    x0 = lambda j, c: j * (len(MG_HOURS) * MG_CW + MG_GAP) + c * MG_CW      # borde izquierdo de la columna

    clouds, fills, lines, barbs, texts, info = [], [], [], [], [], []
    for j, cols in enumerate(grid):
        xc = [x0(j, c) + MG_CW / 2 for c in range(len(cols))]
        xl, xr = x0(j, 0), x0(j, len(cols))
        # nubes: opacidad según cobertura
        for c, col in enumerate(cols):
            for k, z in enumerate(levels):
                cc = sum(w * _lin(p["ccol"], z)[0] for w, _, _, p, _ in col["ms"])
                if cc >= 25:
                    clouds.append(f'<rect x="{x0(j, c) - 2}" y="{bottom - (k + 1) * MG_RH}" width="{MG_CW + 4}" '
                                  f'height="{MG_RH}" opacity="{0.08 + 0.5 * min(cc, 100) / 100:.2f}"/>')
        # térmicas: una mancha por umbral de fuerza
        for th, color in MG_BANDS:
            runs, run = [], []
            for c, col in enumerate(cols):
                zs = [col["elev"] + (col["top"] - col["elev"]) * s / 40 for s in range(41)]
                zs = [z for z in zs if mg_thermal(col, z) >= th]
                if zs:
                    lo = floor if zs[0] - col["elev"] < 120 else zs[0]
                    run.append((c, y(zs[-1]), y(lo)))
                elif run:
                    runs.append(run); run = []
            if run:
                runs.append(run)
            for r in runs:
                hi = [(x0(j, r[0][0]) + 3, r[0][1])] + [(xc[c], a) for c, a, _ in r] + [(x0(j, r[-1][0] + 1) - 3, r[-1][1])]
                lo = [(x0(j, r[-1][0] + 1) - 3, r[-1][2])] + [(xc[c], z) for c, _, z in reversed(r)] + [(x0(j, r[0][0]) + 3, r[0][2])]
                fills.append(f'<path fill="{color}" d="M{hi[0][0]:.0f} {hi[0][1]:.0f}{_smooth(hi)}'
                             f'L{lo[0][0]:.0f} {lo[0][1]:.0f}{_smooth(lo)}Z"/>')
        # tope térmico, nivel de condensación (línea rosada) y techo útil
        top = [(xc[c], y(max(col["top"], col["elev"]))) for c, col in enumerate(cols)]
        top = [(xl, top[0][1])] + top + [(xr, top[-1][1])]
        lines.append(f'<path class="mg-top" d="M{top[0][0]:.0f} {top[0][1]:.0f}{_smooth(top)}"/>')
        cond = [(xc[c], y(min(col["lcl"], levels[-1]))) for c, col in enumerate(cols)]
        lines.append(f'<path class="mg-lcl" d="M{cond[0][0]:.0f} {cond[0][1]:.0f}{_smooth(cond)}"/>')
        use_cols = []
        for col in cols:
            u = usable_top(col["elev"], col["top"], col["wstar"])
            if u is not None and col["lcl"] < col["top"] - 80:
                u = min(u, col["lcl"])
            use_cols.append(u)
        run = []
        for c, u in enumerate(use_cols + [None]):
            if u is not None:
                run.append((xc[c], y(u)))
            elif run:
                if len(run) == 1:
                    run = [(run[0][0] - 8, run[0][1]), (run[0][0] + 8, run[0][1])]
                lines.append(f'<path class="mg-use" d="M{run[0][0]:.0f} {run[0][1]:.0f}{_smooth(run)}"/>')
                run = []
        # viento, techo y lectura al tocar
        for c, col in enumerate(cols):
            here = []
            for k, z in enumerate(levels):
                sp, wd = mg_wind(col, z)
                cls = "w3" if sp >= 35 else "w2" if sp >= 20 else "w1"
                v = min(200, int(sp / 5 + 0.5) * 5)
                barbs.append(f'<use href="#wb{v}" class="{cls}" transform="translate({xc[c]:.0f} {bottom - (k + 0.5) * MG_RH:.0f})'
                             f' rotate({wd:.0f})"/>')
                here.append([round(sp), deg_to_card(wd), round(max(0.0, mg_thermal(col, z)), 1)])
            cu = col["lcl"] < col["top"] - 80
            ceil = round(min(col["top"], col["lcl"]) if cu else col["top"], -1)
            texts.append(f'<text class="mg-ceil" x="{xc[c]:.0f}" y="{bottom + 14}">{ceil:.0f}</text>')
            texts.append(f'<text class="mg-h" x="{xc[c]:.0f}" y="{MG_TOP - 8}">{col["h"]}</text>')
            u = None if use_cols[c] is None else int(round(use_cols[c], -1))
            texts.append(f'<text class="mg-un" x="{xc[c]:.0f}" y="{bottom + 28}">{"—" if u is None else u}</text>')
            info.append([col["h"], int(ceil), here, u])
        hm = lambda t: f"{int(t):02d}:{round((t % 1) * 60) % 60:02d}"
        d = dates[j]
        a = days[j][0]
        texts.append(f'<text class="mg-day" x="{xl + 6}" y="14">{"hoy " if j == 0 else ""}{WD[d.weekday()]} {d.day:02d}</text>'
                     f'<text class="mg-sun" x="{xr - 6}" y="14">sol {hm(a["sunrise"])}–{hm(a["sunset"])}</text>')

    grid_lines = "".join(f'<path d="M{x0(j, c)} {MG_TOP - 20}V{bottom}"/>' for j in range(len(DAYS)) for c in range(len(MG_HOURS) + 1))
    grid_lines += "".join(f'<path d="M0 {bottom - k * MG_RH}H{MG_W}"/>' for k in range(n + 1))
    height = bottom + 34
    axis = "".join(f'<text x="36" y="{bottom - (k + 0.5) * MG_RH + 3.5:.0f}">{z}</text>' for k, z in enumerate(levels))
    meta = {"d": [f'{"hoy " if j == 0 else ""}{WD[d.weekday()]} {d.day:02d}' for j, d in enumerate(dates)],
            "z": levels, "floor": floor, "c": info}
    key = "".join(f'<span><i style="background:{c}"></i>{t:g}</span>' for t, c in MG_BANDS)
    help_ = ("Cada columna es una hora y cada fila una altura en metros sobre el nivel del mar (la escala se comprime arriba). "
             "Banderines: el palo apunta hacia donde viene el viento; pluma = 10 km/h, media = 5, triángulo = 50. "
             "Color de fondo: fuerza de la térmica en m/s, estimada a partir de la capa límite y la radiación. "
             "Gris: nubes. Línea rosada: nivel de condensación (base de nube); si queda bajo el tope térmico, hay cúmulos. "
             f"Números de abajo: techo de cada hora y techo útil, donde la térmica aún llega a {USE_W:g} m/s. GFS e ICON combinados.")
    return (f'<section class="mg" data-site="{i}"{"" if i == DEF else " hidden"}>'
            f'<div class="map-h"><div><b>Viento y térmicas {ttmark(help_)}</b><span>{esc(name)} · 3 días</span></div>'
            f'<button type="button" data-close>Cerrar</button></div>'
            f'<p class="mg-read" aria-live="polite">Toca el gráfico para leer una altura y una hora</p>'
            f'<div class="mg-box"><svg class="mg-axis" width="40" height="{height}" aria-hidden="true">'
            f'<text x="36" y="{MG_TOP - 8}">m</text>{axis}<text x="36" y="{bottom + 14}">techo</text><text x="36" y="{bottom + 28}">útil</text></svg>'
            f'<div class="mg-scroll"><svg class="mg-plot" width="{MG_W}" height="{height}" role="img" '
            f'aria-label="Viento por altura, térmicas, nubes y techo, hora a hora, 3 días" data-g=\'{json.dumps(meta, separators=(",", ":"))}\'>'
            f'<defs><clipPath id="mgc{i}"><rect x="0" y="{MG_TOP}" width="{MG_W}" height="{plot_h}"/></clipPath></defs>'
            f'<g class="mg-grid">{grid_lines}</g>'
            f'<g clip-path="url(#mgc{i})"><g class="mg-cloud">{"".join(clouds)}</g><g class="mg-fill">{"".join(fills)}</g>'
            f'<path class="mg-launch" d="M0 {y(elev_real):.0f}H{MG_W}"/>{"".join(lines)}</g>'
            f'<g class="mg-wind">{"".join(barbs)}</g>{"".join(texts)}'
            f'<rect class="mg-mark" width="{MG_CW}" height="{MG_RH}" hidden/></svg></div></div>'
            f'<div class="mg-key"><div><b>térmica m/s</b>{key}</div>'
            f'<div><span><i class="l tp"></i>tope térmico</span><span><i class="l use"></i>techo útil</span>'
            f'<span><i class="l lcl"></i>nivel de condensación</span><span><i class="l launch"></i>despegue</span></div>'
            f'<div><b>viento km/h</b><span><i style="background:#1d2733"></i>&lt; 20</span><span><i style="background:#9a6200"></i>20–34</span>'
            f'<span><i style="background:#c22f1d"></i>35 o más</span></div></div></section>')


# ---------- portada ----------
UI_ICONS = {
 "storm": ICONS["storm"],
 "wind": ICONS["wind"],
 "cloudy": '<path d="M7 18a4.5 4.5 0 1 1 .8-8.9A5.5 5.5 0 0 1 18.4 10 4 4 0 0 1 17 18z"/>',
 "clear": '<circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"/>',
 "cal": '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M9 3v4M15 3v4"/>',
 "pin": '<path d="M12 21s7-5.8 7-11.5a7 7 0 1 0-14 0C5 15.2 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
 "down": '<path d="M12 5v14M6 13l6 6 6-6"/>',
 "map": '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2z"/><path d="M9 4v14M15 6v14"/>',
}
WD_LONG = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
PHOTOS = ["cb", "storm", "cloudy", "vuelo"]   # img/<k>.jpg, fotos de Unsplash


def ui_ico(k):
    return f'<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">{UI_ICONS[k]}</svg>'


def sky_key(models):
    """Qué ícono representa el día."""
    rain, storm = risk_of(models, "rain")[0], risk_of(models, "storm")[0]
    if rain == 2 or storm == 2:
        return "storm"
    if rain or storm or any(a["cumulus"] for a in models):
        return "cloudy"
    return "clear"


def photo_key(models):
    """Foto de portada: cumulonimbus si hay sobredesarrollo, parapente en vuelo si el día es recomendable."""
    if risk_of(models, "storm")[0]:
        return "cb"
    if risk_of(models, "rain")[0] == 2:
        return "storm"
    if assess(models)[1] == REC[0]:
        return "vuelo"
    return "cloudy"


STAB_TXT = {
    "MUY INESTABLE": "Mucha energía convectiva: las nubes pueden crecer hasta tormenta.",
    "INESTABLE": "El aire caliente sube con facilidad: térmicas bien marcadas.",
    "LEVEMENTE INESTABLE": "El aire permite térmicas, sin mucha fuerza.",
    "ESTABLE": "Al aire caliente le cuesta subir: térmicas débiles.",
    "MUY ESTABLE": "Aire asentado: casi sin térmicas.",
}

def air_state(models):
    """Estado ponderado de la atmósfera: (gradiente, (etiqueta, severidad), altura de inversión o None)."""
    lapse = wavg(models, "lapse")
    convective = sum(a["w"] for a in models if a["convective"]) >= 0.5
    inv = [a for a in models if a["inv_z"] is not None]
    inv_z = wavg(inv, "inv_z") if sum(a["w"] for a in inv) >= 0.5 else None
    return lapse, stab_cat(lapse, convective), inv_z


def hero_blocks(models, i, j, date):
    """Titular, lugar y cifras clave de un sitio y día (mismo criterio que la apreciación)."""
    _, verdict, msg = assess(models)
    idx, pcat, _ = predictability(models, j)
    when = "Hoy" if j == 0 else WD_LONG[date.weekday()]
    key = f"{i}-{j}"
    hidden = "" if (i == DEF and j == 0) else " hidden"
    ceil = wavg(models, "ceiling")
    g_ = wavg(models, "gust_max")
    h0, h1 = wwin(models)
    win = f"{h0:02d}–{h1:02d} h" if h1 > h0 else "—"
    gust = f"{round(g_)} km/h" if g_ is not None else "n/d"
    title = (f'<h1 class="hl" data-hero="{key}" data-sky="{photo_key(models)}"{hidden}>'
             f'<span>{when}</span><span>{esc(verdict[0].lower())}</span></h1>')
    use = wavg(models, "ceil_use")
    use_txt = f"{round(use, -1):.0f} m" if use > models[0]["elev_real"] + 100 else "—"
    facts = (f'<span>techo <b>{round(ceil, -1):.0f} m</b></span>'
             f'<span>techo útil <b>{use_txt}</b></span>'
             f'<span>térmicas <b>{wavg(models, "wbar"):.1f} m/s</b></span>'
             f'<span>rachas <b>{gust}</b></span><span>ventana <b>{win}</b></span>')
    _, stab, inv_z = air_state(models)
    inv_txt = "" if inv_z is None else f' · inversión a {round(inv_z, -2):.0f} m'
    info = (f'<div data-hero="{key}"{hidden}><p class="loc">{ui_ico("pin")}'
            f'<span>{esc(models[0]["name"])} · {models[0]["elev_real"]} m</span></p>'
            f'<p class="hmsg" data-sev="{verdict[1]}">{esc(msg)}</p>'
            f'<p class="airstate" data-sev="{stab[1]}">Atmósfera <b>{stab[0].lower()}</b>{inv_txt}</p>'
            f'<p class="facts">{facts}<span class="predf" data-sev="{pcat[1]}">predictibilidad <b>{idx} %</b></span></p>'
            f'<div class="actions"><button type="button" class="mapbtn" data-map="{i}">{ui_ico("map")}Ver mapa</button>'
            f'<button type="button" class="mapbtn" data-week>{ui_ico("cal")}Próximos 7 días</button>'
            f'<button type="button" class="mapbtn" data-gram>{ui_ico("wind")}Viento y térmicas</button></div></div>')
    return title, info


def _front(color, shapes):
    """Símbolo de frente para la leyenda: línea con triángulos (frío) y/o semicírculos (cálido)."""
    tri = lambda x: f'<path d="M{x-5} 12 L{x} 4 L{x+5} 12 Z"/>'
    semi = lambda x: f'<path d="M{x-5} 12 A5 5 0 0 1 {x+5} 12 Z"/>'
    marks = "".join(tri(x) if k == "t" else semi(x) for k, x in zip(shapes, (10, 24, 38)))
    return (f'<svg viewBox="0 0 48 18" aria-hidden="true" fill="{color}"><path d="M1 12H47" stroke="{color}" '
            f'stroke-width="2"/>{marks}</svg>')

def _letter(t, color, size=15):
    return (f'<svg viewBox="0 0 48 18" aria-hidden="true"><text x="24" y="14" text-anchor="middle" fill="{color}" '
            f'font-family="sans-serif" font-weight="700" font-size="{size}">{t}</text></svg>')

CARTA_KEY_ITEMS = [
    (_letter("A", "#1a1ae6"), "Alta presión", "aire que desciende: tiempo estable y seco, inversión que limita el techo."),
    (_letter("B", "#e61a1a"), "Baja presión", "aire que asciende: nubosidad y posible lluvia."),
    (_letter("b", "#e61a1a", 14), "Baja menor", "depresión débil o local."),
    ('<svg viewBox="0 0 48 18" aria-hidden="true" fill="none" stroke="#111" stroke-width="1.6">'
     '<path d="M1 12C12 2 30 18 47 6"/></svg>', "Isobaras",
     "líneas de igual presión (hPa). Mientras más juntas, más viento."),
    (_front("#1a1ae6", "ttt"), "Frente frío", "avanza aire frío: nubes de desarrollo, chubascos y cambio brusco del viento."),
    (_front("#e61a1a", "sss"), "Frente cálido", "avanza aire cálido: nubes en capas y lluvia persistente."),
    (_front("#99119e", "tst"), "Frente ocluido", "el frente frío alcanzó al cálido: nubosidad y lluvia."),
]
CARTA_KEY = ('<ul class="carta-key">'
             + "".join(f'<li><span class="sym">{sym}</span><span><b>{n}</b>: {t}</span></li>'
                       for sym, n, t in CARTA_KEY_ITEMS)
             + '</ul><p class="carta-how">Chile está a la derecha de la carta. Los sistemas avanzan en general de '
               'izquierda (oeste) a derecha (este): lo que hay sobre el Pacífico frente a la zona central es lo '
               'que puede llegar.</p>')


def map_data():
    """Despegue y centro de la celda que cada modelo usa realmente (Open-Meteo entrega la celda más cercana)."""
    out, owners = [], {}
    for i, s in enumerate(SITES):
        cells = []
        for mk, _, ml, *_ in MODELS:
            d = load(mk, s[0])
            cells.append({"m": ml, "lat": d["latitude"], "lon": d["longitude"],
                          "km": round(_km(s[2], s[3], d["latitude"], d["longitude"]), 1)})
            owners.setdefault((ml, d["latitude"], d["longitude"]), []).append(CODES[s[0]])
        out.append({"code": CODES[s[0]], "name": s[1], "lat": s[2], "lon": s[3], "elev": s[4], "cells": cells})
    for it in out:
        for c in it["cells"]:
            c["shared"] = [o for o in owners[(c["m"], c["lat"], c["lon"])] if o != it["code"]]
    return out


def photo_css():
    """Web: las fotos se sirven como archivos aparte. Artifact: van incrustadas (el sandbox no permite pedirlas)."""
    css = []
    for k in PHOTOS:
        src = HERE / "img" / f"{k}.jpg"
        if WEB:
            (OUT.parent / "img").mkdir(parents=True, exist_ok=True)
            shutil.copy(src, OUT.parent / "img" / src.name)
            url = f"img/{src.name}"
        else:
            url = "data:image/jpeg;base64," + base64.b64encode(src.read_bytes()).decode()
        css.append(f'.bg[data-k="{k}"]{{background-image:url("{url}")}}')
    return "".join(css)


SLOTS = ("titles", "infos", "chips", "segs", "apprs", "panels", "weeks", "grams")


def main():
    global SITES, DEF
    missing = [s[0] for s in SITES if not _usable(s[0])]
    SITES = [s for s in SITES if s[0] not in missing]
    if not SITES:
        sys.exit("sin datos vigentes para ningún despegue: se mantiene la publicación anterior")
    if missing:
        print("fuera de esta publicación, sin datos:", ", ".join(missing))
    keys = [s[0] for s in SITES]
    DEF = keys.index("arqueado") if "arqueado" in keys else 0
    data = {}
    for s in SITES:
        for day in DAYS:
            for m in MODELS:
                data[(s[0], day, m[0])] = analyse(s, day, m)

    for s in SITES:
        for day in DAYS:
            set_weights([data[(s[0], day, m[0])] for m in MODELS])

    # cada despegue lleva su propia hora: uno que no se pudo actualizar muestra la de su dato anterior
    at = {s[0]: _fetched_at(s[0]) for s in SITES}
    latest = max(at.values())
    emitido = latest.strftime("%d-%m-%Y %H:%M")
    emit_of = {k: t.strftime("%d-%m-%Y %H:%M") for k, t in at.items()}

    dates = [datetime.date.fromisoformat(d) for d in DAYS]
    options = site_options(lambda i, s: f'<option value="{i}"{" selected" if i == DEF else ""}>{CODES[s[0]]}</option>')
    options_full = site_options(lambda i, s: f'<option value="{i}"{" selected" if i == DEF else ""}>{esc(s[1])} ({CODES[s[0]]})</option>')
    part = [dict.fromkeys(SLOTS, "") for _ in SITES]   # el HTML propio de cada despegue
    for i, s in enumerate(SITES):
        btns = "".join(
            f'<button type="button" class="chip" data-k="day" data-v="{j}" aria-pressed="{"true" if j == 0 else "false"}">'
            f'{ui_ico(sky_key([data[(s[0], day, md[0])] for md in MODELS]))}'
            f'<span>{"hoy" if j == 0 else f"{WD[dates[j].weekday()]} {dates[j].day:02d}"}</span></button>'
            for j, day in enumerate(DAYS))
        part[i]["chips"] = f'<div class="chips" data-days="{i}"{"" if i == DEF else " hidden"}>{btns}</div>'
    for i, s in enumerate(SITES):
        ms = [data[(s[0], DAYS[0], md[0])] for md in MODELS]
        pc = pcts(ms)
        btns = "".join(
            f'<button type="button" data-k="mod" data-v="{n}" aria-pressed="{"true" if n == 0 else "false"}" '
            f'title="{esc(md[3])}">Modelo {esc(md[2])} <small>{pc[n]} %</small></button>' for n, md in enumerate(MODELS))
        part[i]["segs"] = f'<div class="seg" data-segs="{i}"{"" if i == DEF else " hidden"}>{btns}</div>'
    for i, s in enumerate(SITES):
        for j, day in enumerate(DAYS):
            t_, i_ = hero_blocks([data[(s[0], day, md[0])] for md in MODELS], i, j, dates[j])
            part[i]["titles"] += t_
            part[i]["infos"] += i_

    carta = DATA / "carta.jpg"
    carta_uri = carta_fig = ""
    if carta.exists():
        carta_uri = "data:image/jpeg;base64," + base64.b64encode(carta.read_bytes()).decode()
        cemit = datetime.datetime.fromtimestamp(carta.stat().st_mtime, CL).strftime("%d-%m-%Y %H:%M")
        chelp = ("Análisis de presión al nivel del mar y frentes del Servicio Meteorológico de la "
                 "Armada de Chile (base GFS/NOAA): el contexto de gran escala tras la curva térmica. "
                 "Dorsal / alta (A) sobre el Pacífico = subsidencia, aire seco e inversión que aplana "
                 "el techo y deja térmica azul. Vaguada / baja (B) y sistemas frontales acercándose = "
                 f"gradiente, viento y nubosidad en aumento. Instantánea del {cemit}; la Armada la "
                 "renueva cada ~6 h. Fuente: meteoarmada.directemar.cl.")
        carta_fig = (f'<section class="anchor" id="carta"><h2 class="sec">Carta sinóptica {ttmark(chelp)}</h2>'
                     f'<figure class="carta-fig">'
                     f'<figcaption>Superficie · Armada de Chile</figcaption>'
                     f'<div class="cimg" role="img" aria-label="Carta sinóptica de superficie del '
                     f'Servicio Meteorológico de la Armada de Chile, {cemit}"></div>'
                     f'{CARTA_KEY}'
                     f'<div class="cf-src">{cemit} · <a href="{CARTA_PAGE}">meteoarmada.directemar.cl</a></div>'
                     f'</figure></section>')

    wk_help = ("Nubes: cobertura diurna (10–19 h), 10 marcas = 100 %. Lluvia: mm del día, lleno desde 12 mm. "
               "Viento: media 10–19 h, lleno = 40 km/h; la flecha indica hacia dónde sopla. Temperatura: máxima, lleno = 40 °C. "
               "Cifras: máxima / mínima en °C. ★ = sin riesgo de lluvia, sobredesarrollo ni viento fuerte (GFS + ICON). "
               "Techo en metros sobre el nivel del mar y térm. = intensidad media de las térmicas en las horas centrales (GFS + ICON). El resto es GFS en superficie: la confianza baja desde el día 4–5.")
    record = []
    for i, s_ in enumerate(SITES):
        wd = week_days(s_[0])
        if wd:
            analysed = week_models(s_, [d["date"].isoformat() for d in wd])
            for d_, ms_ in analysed.items():
                j_ = (datetime.date.fromisoformat(d_) - _BASE).days
                # se registra sólo el pronóstico del mismo día, y sólo con datos bajados hoy
                if j_ == 0 and at[s_[0]].date() == _BASE:
                    record.append(forecast_record(s_[0], d_, j_, ms_))
            good = {d_ for d_, ms_ in analysed.items() if assess(ms_)[1] == REC[0]}
            ceil = {d_: wavg(ms_, "ceiling") for d_, ms_ in analysed.items()}
            therm = {d_: wavg(ms_, "wbar") for d_, ms_ in analysed.items()}
            part[i]["weeks"] = (f'<section class="wk" data-site="{i}"{"" if i == DEF else " hidden"}>'
                      f'<div class="map-h"><div><b>Próximos 7 días {ttmark(wk_help)}</b><span>{esc(s_[1])}</span></div>'
                      f'<button type="button" data-close>Cerrar</button></div>'
                      f'<div class="card wk-in">{html_week(wd, good, ceil, therm)}</div></section>')

    for i, s in enumerate(SITES):
        part[i]["grams"] = windgram(i, s, data, dates)

    for i, s in enumerate(SITES):
        for j, day in enumerate(DAYS):
            dd = datetime.date.fromisoformat(day)
            dl = ("hoy " if j == 0 else "") + f'{WD[dd.weekday()]} {dd.day:02d}-{MES[dd.month-1]}'
            part[i]["apprs"] += render_appr([data[(s[0], day, md[0])] for md in MODELS], i, j, dl)

    for i, s in enumerate(SITES):
        for j, day in enumerate(DAYS):
            for n, md in enumerate(MODELS):
                part[i]["panels"] += render_site(data[(s[0], day, md[0])], i, j, n)

    # web: la página lleva sólo el despegue inicial y baja los demás al elegirlos (sitios/<clave>.html);
    # el Artifact no puede pedir archivos, así que los lleva todos
    def slot(k):
        inner = part[DEF][k] if WEB else "".join(p[k] for p in part)
        return f'<div data-slot="{k}">{inner}</div>'
    rate_menu = '<button type="button" data-rate>Calificar el pronóstico</button>' if WEB else ''
    rate_btn = '<button type="button" class="weekbtn" data-rate>★ ¿Volaste? Califica el pronóstico</button>' if WEB else ''
    upd_btn = '' if WEB else '<button type="button" id="btnUpdate">Actualizar pronóstico</button>'
    upd_dlg = '' if WEB else f'''<dialog id="dlgUpdate" class="upd-dlg">
  <form method="dialog">
    <h3>Actualizar pronóstico</h3>
    <p>Esta página es una <b>foto</b> de la corrida emitida el <b>{emitido}</b>. El sandbox del Artifact bloquea peticiones externas: no puede traer datos nuevos por sí sola, hay que pedírselo a Claude en esta conversación.</p>
    <p>Pega este mensaje en el chat:</p>
    <textarea id="updMsg" readonly rows="3">Actualiza el pronóstico de vuelo a vela: corré python3 build.py --fetch en Pronostico_exp/vuelo-a-vela/ y volvé a publicar el mismo Artifact (misma URL).</textarea>
    <p id="updCopied" class="upd-copied" hidden>Copiado ✓</p>
    <div class="upd-actions">
      <button type="button" id="updCopy" class="primary">Copiar mensaje</button>
      <button value="close">Cerrar</button>
    </div>
  </form>
</dialog>'''
    web_head = ('<!doctype html><html lang="es"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
                '<meta name="theme-color" content="#131811">'
                # instalable como app (PWA)
                '<link rel="manifest" href="manifest.webmanifest">'
                '<link rel="icon" href="icon-192.png"><link rel="apple-touch-icon" href="icon-180.png">'
                '<meta name="mobile-web-app-capable" content="yes">'
                '<meta name="apple-mobile-web-app-capable" content="yes">'
                '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'
                '<meta name="apple-mobile-web-app-title" content="Vuelo a Vela">') if WEB else ''
    if WEB:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        for f in (HERE / "pwa").iterdir():
            if not f.name.startswith("."):
                shutil.copy(f, OUT.parent / f.name)
        stamp = latest.isoformat(timespec="seconds")
        (OUT.parent / "pronostico.json").write_text(
            json.dumps({"emitido": stamp, "pronosticos": record}, ensure_ascii=False), encoding="utf-8")
    foot_lim = ('Este panel es una <b>foto</b> de una corrida; se regenera sola tres veces al día (hacia las 8:00, 12:00 y 14:00, hora de Chile; GitHub puede atrasarla).' if WEB else
                'Este panel es una <b>foto</b> de una corrida; no se actualiza solo (el sandbox del Artifact bloquea peticiones externas, por eso los datos van incrustados).')
    css = (HERE / "ui" / "style.css").read_text(encoding="utf-8")
    js = (HERE / "ui" / "app.js").read_text(encoding="utf-8")
    if carta_uri:
        css += f'.cimg{{background-image:url("{carta_uri}")}}'
    css += photo_css()
    map_json = json.dumps(map_data(), ensure_ascii=False).replace("</", "<\\/")
    bgs = "".join(f'<div class="bg" data-k="{k}"></div>' for k in PHOTOS)
    first_models = [data[(SITES[DEF][0], DAYS[0], md[0])] for md in MODELS]
    emit_def = emit_of[SITES[DEF][0]] if WEB else emitido
    emit_d, emit_h = emit_def[:5], emit_def[-5:]
    files_json = "null"
    if WEB:
        (OUT.parent / "sitios").mkdir(parents=True, exist_ok=True)
        for i, s in enumerate(SITES):
            (OUT.parent / "sitios" / f"{s[0]}.html").write_text(
                f'<i data-emit="{emit_of[s[0]]}"></i>'
                + "".join(f'<template data-for="{k}">{part[i][k]}</template>' for k in SLOTS), encoding="utf-8")
        files_json = json.dumps({"v": int(time.time()), "keys": [s[0] for s in SITES]})
    tpl = f'''{web_head}<title>Pronóstico para Vuelo a Vela RM</title>
<meta name="description" content="Sondeo de modelo (GFS / ICON) para sitios de parapente de la Región Metropolitana, en reemplazo del boletín DMC sin radiosonda.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Quicksand:wght@300;400;500;600;700&family=Figtree:wght@400;500;600;700&family=DM+Mono:wght@400;500&display=swap">
<style>
{css}
</style>

<header class="hero" id="hero" data-emit="{emit_def}" data-day="{dates[0]:%d-%m-%Y}" data-def="{DEF}" data-sky="{photo_key(first_models)}">
  {bgs}
  <div class="top">
    <button type="button" class="burger" id="btnMenu" aria-label="Menú"><i></i><i></i><i></i></button>
    <div class="stamp"><b>Emitido {emit_d} · {emit_h}</b><span>Open-Meteo · GFS + ICON</span></div>
  </div>
  <div class="hero-b">
    <p class="stale" data-stale hidden></p>
    <p class="kicker">Pronóstico para vuelo a vela</p>
    {slot("titles")}
    {slot("infos")}
    <div class="pick">
      <label><span>Despegue</span><select data-site-pick>{options_full}</select></label>
      <a class="round" href="#apreciacion" aria-label="Ver la apreciación del día">{ui_ico("down")}</a>
    </div>
    <p class="stale main" data-loaderr hidden></p>
  </div>
</header>

<main class="sheet">
  <nav class="dock" aria-label="Despegue y día">
    <select data-site-pick aria-label="Despegue">{options}</select>
    {slot("chips")}
  </nav>
  <div class="narrow">
    <p class="stale main" data-stale hidden></p>
    <p class="stale main" data-loaderr hidden></p>
    <div id="apreciacion" class="anchor">{slot("apprs")}</div>
    <button type="button" class="weekbtn" data-week>{ui_ico("cal")}Próximos 7 días</button>
    {rate_btn}
    {carta_fig}
  </div>
  <details id="detalle" class="fold anchor">
    <summary><h2 class="sec">Detalle por modelo</h2></summary>
    {slot("segs")}
    {slot("panels")}
  </details>
  <footer>
    <details><summary>Modelos</summary>
    <p><b>GFS</b> (NCEP, ~13 km) trae capa límite convectiva e índice de levantamiento (LI) nativos. <b>ICON</b> (DWD, ~13 km global) no publica esos campos en Open-Meteo: el techo se calcula aquí por el <b>método del índice térmico</b> (adiabática seca desde la superficie hasta cortar el perfil del entorno) y el LI se marca <b>n/d</b> — el riesgo de sobredesarrollo con ICON se evalúa sólo con CAPE y nubosidad media. Muchos pilotos encuentran ICON mejor en la cordillera de Santiago porque resuelve mejor la inversión de subsidencia; conviene contrastar los dos.</p>
    <p><b>Estabilidad del aire</b> (14 h): cuánto se enfría el ambiente por km en 1500 m desde el despegue (sin los primeros 300 m sobre el suelo). Desde 8 °C/km, inestable; 6,5 a 8, levemente inestable; 4 a 6,5, estable; menos de 4, muy estable. Con CAPE ≥ 300 J/kg o LI ≤ −3 se marca muy inestable. Es informativo: no cambia la recomendación del día.</p></details>
    <details><summary>Método</summary>
    <p>Perfil vertical horario del modelo (temperatura, humedad, viento y altura geopotencial en 925→300 hPa) más radiación y CAPE, vía Open-Meteo. <b>Techo</b> = altura de la capa límite; <b>base de nube</b> = nivel de condensación por convección (Espy); <b>velocidad vertical</b> = w* estimado del flujo de calor sensible y la profundidad de la capa límite; <b>ascenso neto útil</b> ≈ 0,8·w* − 1 m/s; <b>viento en superficie</b> = viento y rachas a 10 m del modelo en la franja 10–19 h. Son estimaciones, no observaciones.</p></details>
    <details><summary>Limitaciones</summary>
    <p>~13 km + interpolación suaviza el relieve andino: la elevación del modelo no coincide con el despegue real y las brisas de valle, convergencias y efecto foehn locales no se resuelven. {foot_lim}</p></details>
    <details><summary>Fuentes</summary>
    <p>Pronóstico: <a href="https://open-meteo.com/">Open-Meteo</a> (GFS/NCEP, ICON/DWD). Carta sinóptica de superficie: <a href="{CARTA_PAGE}">Servicio Meteorológico de la Armada de Chile</a>. Archivo histórico del sondeo 85586: <a href="https://weather.uwyo.edu/">U. de Wyoming</a>, <a href="https://www.ncei.noaa.gov/products/weather-balloon/integrated-global-radiosonde-archive">NOAA IGRA v2</a>. Formato de referencia: boletín «Pronóstico para Vuelo a Vela» de la <a href="https://www.meteochile.gob.cl/">DMC</a>. Fotos: <a href="https://unsplash.com/es/s/fotos/clouds-storms">Unsplash</a>.</p></details>
  </footer>
</main>

<dialog class="mapdlg" id="mapDlg" aria-label="Mapa del punto de pronóstico">
  <div class="map-h"><div><b id="mapTitle"></b><span id="mapSub"></span></div><button type="button" id="mapClose">Cerrar</button></div>
  <div id="map" role="img" aria-label="Mapa con el despegue y el punto que usa cada modelo"></div>
  <ul class="map-key" id="mapKey"></ul>
  <p class="map-note">El modelo no calcula en el despegue: promedia celdas de ~13 km y el pronóstico sale del <b>centro de la celda</b> más cercana.</p>
  <a id="mapExt" href="#" target="_blank" rel="noopener">Abrir en OpenStreetMap ↗</a>
</dialog>
<dialog class="sheetdlg" id="weekDlg" aria-label="Pronóstico de 7 días">{slot("weeks")}</dialog>
<dialog class="sheetdlg" id="gramDlg" aria-label="Viento y térmicas, 3 días">{slot("grams")}</dialog>
{barb_defs()}
<dialog class="sheetdlg" id="popDlg" aria-label="Detalle del modelo">
  <div class="pop-x"><button type="button" data-close>Cerrar</button></div>
  <div id="popBody"></div>
</dialog>
<dialog class="menu" id="menu">
  <nav>
    <a href="#hero">Inicio</a>
    <a href="#apreciacion">Apreciación del día</a>
    <button type="button" data-gram>Viento y térmicas (3 días)</button>
    <button type="button" data-week>Próximos 7 días</button>
    {rate_menu}
    <a href="#carta">Carta sinóptica</a>
    <a href="#detalle">Detalle por modelo</a>
    {upd_btn}
    <button type="button" class="close">Cerrar</button>
  </nav>
</dialog>
{upd_dlg}
{survey_html(record) if WEB else ""}

<script type="application/json" id="mapdata">{map_json}</script>
<script>window.MAP_LIVE={"true" if WEB else "false"};window.SITE_FILES={files_json};</script>
<script>
{js}
</script>'''
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(tpl, encoding="utf-8")
    print("wrote", OUT, OUT.stat().st_size, "bytes")
    for (sk, day, mk), a in data.items():
        print(f"{sk:10} {day} {mk:4} {a['verdict'][0]:12} band {round(a['band']):4}  "
              f"w* {a['wbar']:.1f}  wind {round(a['wmean']):2}  cu {a['cumulus']}  win {a['win']}  LI {a['li']}")


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        fetch()
    main()
