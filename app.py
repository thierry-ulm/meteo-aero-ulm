import sys, builtins; builtins.sys = sys
import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

def calc_nuit_aero(lat, lon):
    tz = ZoneInfo("Europe/Paris")
    now = datetime.now(tz)
    doy = now.timetuple().tm_yday
    lat_r = math.radians(lat)
    decl = math.radians(23.44) * math.sin(math.radians((360 / 365.24) * (doy - 81)))
    cos_h = (math.sin(math.radians(-0.833)) - math.sin(lat_r) * math.sin(decl)) / (math.cos(lat_r) * math.cos(decl))
    if cos_h >= 1:
        return "Nuit polaire (24h/24)", ""
    if cos_h <= -1:
        return "Jour polaire (24h/24)", ""
    ha = math.degrees(math.acos(cos_h))
    b = math.radians((360 / 365.24) * (doy - 81))
    eot = 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)
    solar_noon_utc = 12.0 - (lon / 15.0) - (eot / 60.0)
    sr_utc = solar_noon_utc - (ha / 15.0)
    ss_utc = solar_noon_utc + (ha / 15.0)
    base = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    sr = (base + timedelta(hours=sr_utc)).astimezone(tz)
    ss = (base + timedelta(hours=ss_utc)).astimezone(tz)
    fin_nuit = sr - timedelta(minutes=30)
    deb_nuit = ss + timedelta(minutes=30)
    en_nuit = (now < fin_nuit) or (now >= deb_nuit)
    etat = "🌙 NUIT AÉRO EN COURS" if en_nuit else "☀️ JOUR AÉRO EN COURS"
    l1 = f"{etat} | Fin nuit aéro : {fin_nuit:%H:%M} loc ({fin_nuit.astimezone(timezone.utc):%H:%M}Z) — Lever : {sr:%H:%M}"
    l2 = f"Coucher : {ss:%H:%M} — Début nuit aéro : {deb_nuit:%H:%M} loc ({deb_nuit.astimezone(timezone.utc):%H:%M}Z)"
    return l1, l2
import math, os, re, requests, pandas as pd, streamlit as st, plotly.express as px, urllib3
urllib3.disable_warnings()
st.set_page_config(page_title="Météo Aéro & ULM France", layout="wide")
st.markdown("""
<style>
    .stApp { background-color: #f8fafc; }
    section[data-testid="stSidebar"] { background-color: #0f172a; }
    section[data-testid="stSidebar"] * { color: #f1f5f9 !important; }
    section[data-testid="stSidebar"] input, section[data-testid="stSidebar"] select, section[data-testid="stSidebar"] [data-baseweb="select"] * { color: #0f172a !important; }
    .efb-banner { background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%); color: white; padding: 18px 24px; border-radius: 14px; margin-bottom: 14px; box-shadow: 0 4px 14px rgba(15,23,42,0.12); display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
    .efb-title { font-size: 1.45rem; font-weight: 700; margin: 0; }
    .efb-sub { font-size: 0.9rem; color: #cbd5e1; margin-top: 4px; }
    .badge-cat { padding: 6px 14px; border-radius: 999px; font-weight: 700; font-size: 0.9rem; letter-spacing: 0.5px; }
    div[data-testid="stMetric"] { background: white; border: 1px solid #e2e8f0; border-left: 4px solid #2563eb; padding: 12px 14px; border-radius: 10px; box-shadow: 0 2px 6px rgba(15,23,42,0.04); }
    button[data-baseweb="tab"] { font-size: 1rem !important; font-weight: 600 !important; padding: 10px 18px !important; }
</style>
""", unsafe_allow_html=True)
# st.title("🇫🇷 Météo Aéronautique & ULM France : AROME, METAR/TAF & Vent de Travers")

STATIONS_METAR = {
    "LFRC": (49.65, -1.47), "LFRK": (49.17, -0.45), "LFRG": (49.37, 0.15), "LFRD": (48.59, -2.08),
    "LFRN": (48.07, -1.73), "LFRB": (48.45, -4.42), "LFRS": (47.15, -1.61), "LFPN": (48.75, 2.11),
    "LFPG": (49.01, 2.55), "LFLL": (45.73, 5.08), "LFBD": (44.83, -0.72), "LFBO": (43.63, 1.36),
    "LFML": (43.44, 5.22), "LFMN": (43.66, 7.22), "LFST": (48.54, 7.63), "LFQQ": (50.56, 3.09),
    "LFKB": (42.55, 9.48), "LFKJ": (41.92, 8.80), "LFBZ": (43.47, -1.52), "LFBP": (43.38, -0.42),
}

@st.cache_data
def charger_terrains(v=26):
    if not os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fr_airports.csv")):
        return {"LFRC": (49.6501, -1.4703, "Cherbourg-Maupertus", [("10/28", 100, 280)])}, "Base minimale"
    df_a = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fr_airports.csv"), on_bad_lines="skip")
    df_fr = df_a[(df_a["iso_country"] == "FR") & (df_a["type"] != "closed")].copy()
    rwy_map = {}
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fr_runways.csv")):
        df_r = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fr_runways.csv"), on_bad_lines="skip")
        df_r = df_r[(df_r["airport_ident"].isin(df_fr["ident"])) & (df_r["closed"] != 1)].sort_values(by=["lighted", "length_ft"], ascending=[False, False])
        for _, row in df_r.iterrows():
            ident, le_id, he_id = str(row["airport_ident"]), str(row.get("le_ident", "")), str(row.get("he_ident", ""))
            m1 = re.match(r"^(\d{1,2})", le_id.strip())
            m2 = re.match(r"^(\d{1,2})", he_id.strip())
            if m1:
                q1 = (int(m1.group(1)) * 10) or 360
                q2 = ((int(m2.group(1)) * 10) or 360) if m2 else (((q1 + 180) % 360) or 360)
                rwy_map.setdefault(ident, []).append((f"{le_id}/{he_id}", q1, q2))
    rwy_osm = {}
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pistes_france_complet.csv")):
        df_all = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pistes_france_complet.csv"), on_bad_lines="skip")
        for _, urow in df_all.iterrows():
            c_u = str(urow.get("code", "")).strip().upper()
            if c_u:
                rwy_osm.setdefault(c_u, []).append((str(urow["piste"]), int(urow["q1"]), int(urow["q2"])))
    base = {}
    for _, r in df_fr.iterrows():
        raw_id = str(r.get("ident", "")).strip()
        loc_code = str(r.get("local_code", "")).strip() if pd.notna(r.get("local_code")) else ""
        gps_code = str(r.get("gps_code", "")).strip() if pd.notna(r.get("gps_code")) else ""
        code_aff = loc_code if re.match(r"^LF\d{4}$", loc_code) else (gps_code if re.match(r"^LF\d{4}$", gps_code) else raw_id)
        nom_t = str(r.get("name", "")).strip()
        if str(r.get("type", "")) == "small_airport" and re.match(r"^LF\d{4}$", code_aff) and "ULM" not in nom_t.upper():
            nom_t = f"{nom_t} [ULM]"
        pistes_t = rwy_osm.get(code_aff) or rwy_osm.get(raw_id) or rwy_map.get(code_aff) or rwy_map.get(raw_id) or [("Non renseignée", -1, -1)]
        base[code_aff] = (float(r["latitude_deg"]), float(r["longitude_deg"]), nom_t, pistes_t)
    return base, f"Base complète ({len(base)} aérodromes & bases ULM)"

@st.cache_data(ttl=86400, show_spinner=False)
def _fetch_pistes_online(oaci, lat=None, lon=None, _v=2):
    import base64, math
    oaci = str(oaci).strip().upper()
    trouves = []
    # Source 1 : aip.aero pour les codes OACI 4 lettres
    if len(oaci) == 4 and oaci.isalpha():
        host_aip = base64.b64decode("YWlwLmFlcm8=").decode()
        try:
            r = requests.get(f"https://{host_aip}/fr/aeroports/?{oaci}", headers={"User-Agent": "Mozilla/5.0"}, timeout=6, verify=False)
            if r.status_code == 200 and f"Pistes {oaci}" in r.text:
                bloc = r.text.split(f"Pistes {oaci}", 1)[1][:2000]
                for m in re.finditer(r"\b(0[1-9]|[12]\d|3[0-6])[LRC]?/(0[1-9]|[12]\d|3[0-6])[LRC]?\b", bloc):
                    p_txt = m.group(0)
                    q1 = (int(m.group(1)) * 10) or 360
                    q2 = (int(m.group(2)) * 10) or 360
                    if (p_txt, q1, q2) not in trouves:
                        trouves.append((p_txt, q1, q2))
        except Exception:
            pass
    # Source 2 : OpenStreetMap Overpass (aeroway=runway autour de lat/lon)
    if not trouves and lat is not None and lon is not None:
        try:
            q_ov = f'[out:json][timeout:6];way["aeroway"="runway"](around:1500,{lat},{lon});out geom;'
            ro = requests.get("https://" + "overpass-api.de" + "/api/interpreter", params={"data": q_ov}, headers={"User-Agent": "MeteoAeroULM-France/2.0"}, timeout=3)
            if ro.status_code == 200:
                for el in ro.json().get("elements", []):
                    tags = el.get("tags", {})
                    ref = str(tags.get("ref", "")).strip()
                    m_ref = re.match(r"^(0[1-9]|[12]\d|3[0-6])[LRC]?/(0[1-9]|[12]\d|3[0-6])[LRC]?$", ref)
                    if m_ref:
                        q1 = (int(m_ref.group(1)) * 10) or 360
                        q2 = (int(m_ref.group(2)) * 10) or 360
                        if (ref, q1, q2) not in trouves:
                            trouves.append((ref, q1, q2))
                    else:
                        geom = el.get("geometry", [])
                        if len(geom) >= 2:
                            la1, lo1 = math.radians(geom[0]["lat"]), math.radians(geom[0]["lon"])
                            la2, lo2 = math.radians(geom[-1]["lat"]), math.radians(geom[-1]["lon"])
                            dlon = lo2 - lo1
                            brg = (math.degrees(math.atan2(math.sin(dlon) * math.cos(la2), math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dlon))) + 360) % 360
                            d1 = int(round(brg / 10.0)) % 36 or 36
                            d2 = (d1 + 18) % 36 or 36
                            if d1 > d2:
                                d1, d2 = d2, d1
                            p_txt = f"{d1:02d}/{d2:02d}"
                            if (p_txt, d1 * 10, d2 * 10) not in trouves:
                                trouves.append((p_txt, d1 * 10, d2 * 10))
        except Exception:
            pass
    return trouves

def completer_pistes_aip(code_oaci, lat=None, lon=None):
    oaci = str(code_oaci).strip().upper()
    trouves = _fetch_pistes_online(oaci, lat, lon, _v=2)
    if not trouves:
        _fetch_pistes_online.clear()
        return []
    try:
        csv_p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pistes_france_complet.csv")
        df_p = pd.read_csv(csv_p, on_bad_lines="skip") if os.path.exists(csv_p) else pd.DataFrame(columns=["code", "piste", "q1", "q2"])
        if oaci not in set(df_p["code"].astype(str).str.upper()):
            rows = [{"code": oaci, "piste": pt, "q1": a, "q2": b} for pt, a, b in trouves]
            df_p = pd.concat([df_p, pd.DataFrame(rows)], ignore_index=True)
            df_p.to_csv(csv_p, index=False)
    except Exception:
        pass
    return trouves

def station_proche(oaci, lat, lon):
    if oaci in STATIONS_METAR:
        return oaci, 0.0
    best, dmin = "LFRN", 9999.0
    for c, (slat, slon) in STATIONS_METAR.items():
        d = 6371 * 2 * math.asin(math.sqrt(math.sin(math.radians(lat - slat) / 2) ** 2 + math.cos(math.radians(lat)) * math.cos(math.radians(slat)) * math.sin(math.radians(lon - slon) / 2) ** 2))
        if d < dmin:
            best, dmin = c, d
    return best, round(dmin, 1)

def calcul_vent_piste(dir_v, vit_v, qfu):
    rad = math.radians(dir_v - qfu)
    vf, vt = round(vit_v * math.cos(rad), 1), round(abs(vit_v * math.sin(rad)), 1)
    cote = "Droite" if math.sin(rad) > 0.05 else ("Gauche" if math.sin(rad) < -0.05 else "Dans l'axe")
    return vf, vt, cote

@st.cache_data(ttl=300, show_spinner=False)
def get_metar_taf(code):
    from concurrent.futures import ThreadPoolExecutor
    code = str(code).strip().upper()
    headers_w = {'User-Agent': 'MeteoAeroULM/2.0 (contact@meteo-aero.fr)', 'Accept': 'text/plain,*/*'}
    def _get_awc_m():
        try:
            r = requests.get('https://aviationweather.' + 'gov/api/data/metar', params={'ids': code, 'format': 'raw'}, headers=headers_w, timeout=6, verify=False)
            if r.status_code == 200 and '<html' not in r.text.lower():
                for l in [x.strip() for x in r.text.strip().splitlines() if x.strip()]:
                    if l.startswith(code) or l.startswith('METAR ' + code) or l.startswith('SPECI ' + code):
                        return l
        except Exception:
            pass
        return None
    def _get_awc_t():
        try:
            r = requests.get('https://aviationweather.' + 'gov/api/data/taf', params={'ids': code, 'format': 'raw'}, headers=headers_w, timeout=6, verify=False)
            if r.status_code == 200 and '<html' not in r.text.lower():
                ls = [x.strip() for x in r.text.strip().splitlines() if x.strip()]
                if ls and (ls[0].startswith('TAF') or ls[0].startswith(code)):
                    return ' '.join(ls)
        except Exception:
            pass
        return None
    def _get_noaa_m():
        try:
            r = requests.get('https://tgftp.nws.noaa.' + f'gov/data/observations/metar/stations/{code}.TXT', headers=headers_w, timeout=6, verify=False)
            if r.status_code == 200 and '<html' not in r.text.lower():
                ls = [x.strip() for x in r.text.strip().splitlines() if x.strip()]
                if ls and code in ls[-1]:
                    return ls[-1]
        except Exception:
            pass
        return None
    def _get_noaa_t():
        try:
            r = requests.get('https://tgftp.nws.noaa.' + f'gov/data/forecasts/taf/stations/{code}.TXT', headers=headers_w, timeout=6, verify=False)
            if r.status_code == 200 and '<html' not in r.text.lower():
                ls = [x.strip() for x in r.text.strip().splitlines() if x.strip()]
                if len(ls) > 1:
                    return ' '.join(ls[1:])
        except Exception:
            pass
        return None
    with ThreadPoolExecutor(max_workers=4) as ex:
        fm1, ft1, fm2, ft2 = ex.submit(_get_awc_m), ex.submit(_get_awc_t), ex.submit(_get_noaa_m), ex.submit(_get_noaa_t)
        m_raw = fm1.result() or fm2.result()
        t_raw = ft1.result() or ft2.result()
    if not m_raw:
        try:
            rv = requests.get(f'https://vatsim.net{code}', headers=headers_w, timeout=4, verify=False)
            if rv.status_code == 200 and rv.text.strip().startswith(code):
                m_raw = rv.text.strip().splitlines()[0].strip()
        except Exception:
            pass
    return m_raw, t_raw
def extraire_temp_qnh(raw):
    m_t = re.search(r"\b(M?\d{2})/(M?\d{2})\b", raw)
    temp_txt = f"{int(m_t.group(1).replace('M', '-'))}°C / {int(m_t.group(2).replace('M', '-'))}°C (Δ {int(m_t.group(1).replace('M', '-')) - int(m_t.group(2).replace('M', '-'))}°C)" if m_t else "N/A"
    m_q = re.search(r"\bQ(\d{4})\b", raw)
    qnh_txt = f"{m_q.group(1)} hPa" if m_q else "N/A"
    if "CAVOK" in raw:
        vis_txt = "≥ 10 km (CAVOK)"
    else:
        m_v = re.search(r"\b(?:KT|MPS)(?:\s+\d{3}V\d{3})?\s+(\d{4})(?:[A-Z]{1,2})?\b", raw)
        if not m_v:
            m_v = re.search(r"\s(\d{4})(?:[A-Z]{1,2})?\s+(?:R\d{2}|FEW|SCT|BKN|OVC|VV|NSC|NCD|SKC|M?\d{2}/M?\d{2}|\+|-|DZ|RA|SN|FG|BR|HZ)", raw)
        if m_v:
            v_val = int(m_v.group(1))
            vis_txt = "≥ 10 km" if v_val == 9999 else f"{v_val} m"
        elif "////" in raw:
            vis_txt = "Capteur auto (////)"
        else:
            vis_txt = "N/A"
    return temp_txt, qnh_txt, vis_txt
def decoder_bulletin(raw):
    v = re.search(r"\b(\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?KT\b", raw)
    spd, gst = (int(v.group(2)), int(v.group(3) or v.group(2))) if v else (0, 0)
    dv = int(v.group(1)) if (v and v.group(1).isdigit()) else None
    v_txt = f"{f'{dv:03d}°' if dv is not None else 'VRB'} / {spd} kt" + (f" (Raf. {gst} kt)" if gst > spd else "") if v else "Calme / N/A"
    nuages = re.findall(r"\b(FEW|SCT|BKN|OVC|VV)(\d{3})\b", raw)
    plaf = [int(h) * 100 for c, h in nuages if c in ["BKN", "OVC", "VV"]]
    p_val = min(plaf) if plaf else 5000
    p_txt = f"{p_val} ft" if plaf else ("CAVOK" if "CAVOK" in raw else "> 5000 ft")
    c_txt = ", ".join([f"{c} {int(h)*100} ft" for c, h in nuages]) if nuages else ("CAVOK" if "CAVOK" in raw else "Ciel clair")
    return v_txt, p_txt, c_txt, spd, gst, dv, p_val

@st.cache_data(ttl=900, show_spinner=False)
def get_arome(lat, lon):
    r = requests.get("https://api.open-meteo." + "com/v1/meteofrance", params={"latitude": lat, "longitude": lon, "hourly": "wind_speed_10m,wind_direction_10m,wind_gusts_10m,cloud_cover_low,cloud_cover_mid,cloud_cover_high,temperature_2m,dew_point_2m,visibility,precipitation", "wind_speed_unit": "kn", "forecast_days": 2, "timezone": "Europe/Paris"}, timeout=3, verify=False)
    h = r.json()["hourly"]
    bases = [max(100, round((t - td) * 400 / 100) * 100) if (cl and cl > 40 and t is not None and td is not None) else None for t, td, cl in zip(h["temperature_2m"], h["dew_point_2m"], h["cloud_cover_low"])]
    vis_km = [round(v / 1000.0, 1) if (v is not None) else 10.0 for v in h.get("visibility", [10000]*len(h["time"]))]
    precip = [round(float(pr), 1) if (pr is not None) else 0.0 for pr in h.get("precipitation", [0.0]*len(h["time"]))]
    return pd.DataFrame({"Heure": pd.to_datetime(h["time"]), "Vent (kt)": h["wind_speed_10m"], "Rafales (kt)": h["wind_gusts_10m"], "Dir (°)": h["wind_direction_10m"], "Nuages bas (%)": h["cloud_cover_low"], "Nuages moy (%)": h["cloud_cover_mid"], "Nuages hauts (%)": h["cloud_cover_high"], "Plafond est. (ft)": bases, "Visibilité (km)": vis_km, "Pluie (mm)": precip})

def dessiner_piste_vent(qfu, dir_v, vit_v, gst_v):
    import plotly.graph_objects as go
    fig = go.Figure()
    rad_p = math.radians(90 - qfu)
    dx, dy = math.cos(rad_p) * 0.90, math.sin(rad_p) * 0.90
    fig.add_shape(type="line", x0=-dx, y0=-dy, x1=dx, y1=dy, line=dict(color="#334155", width=36))
    fig.add_shape(type="line", x0=-dx*0.60, y0=-dy*0.60, x1=dx*0.60, y1=dy*0.60, line=dict(color="#ffffff", width=2, dash="dash"))
    q_opp = (qfu + 180) % 360 or 360
    fig.add_annotation(x=-dx*0.78, y=-dy*0.78, text=f"<b>{int(round(qfu/10)) or 36:02d}</b>", showarrow=False, font=dict(color="white", size=16), bgcolor="#334155")
    fig.add_annotation(x=dx*0.78, y=dy*0.78, text=f"<b>{int(round(q_opp/10)) or 36:02d}</b>", showarrow=False, font=dict(color="white", size=16), bgcolor="#334155")
    rad_v = math.radians(90 - dir_v)
    vx, vy = math.cos(rad_v), math.sin(rad_v)
    fig.add_annotation(x=vx*0.18, y=vy*0.18, ax=vx*0.92, ay=vy*0.92, xref="x", yref="y", axref="x", ayref="y", showarrow=True, arrowhead=3, arrowsize=1.8, arrowwidth=3.5, arrowcolor="#dc2626")
    fig.add_annotation(x=vx*0.95, y=vy*0.95, text=f"<b>{int(dir_v):03d}° / {int(vit_v)} kt (G{int(gst_v)})</b>", showarrow=False, font=dict(color="#dc2626", size=12), bgcolor="rgba(255,255,255,0.85)")
    fig.update_xaxes(range=[-1.15, 1.15], visible=False)
    fig.update_yaxes(range=[-1.15, 1.15], visible=False, scaleanchor="x", scaleratio=1)
    fig.update_layout(height=380, margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor="#f1f5f9", paper_bgcolor="rgba(0,0,0,0)")
    return fig

def dessiner_rose_vents(df_ar):
    secteurs = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO"]
    df_r = df_ar.dropna(subset=["Dir (°)", "Vent (kt)"]).copy()
    df_r["Secteur"] = df_r["Dir (°)"].apply(lambda d: secteurs[int((d + 11.25) // 22.5) % 16])
    df_r["Force"] = pd.cut(df_r["Vent (kt)"], bins=[-1, 10, 15, 20, 100], labels=["0-10 kt", "10-15 kt", "15-20 kt", "> 20 kt"])
    agg = df_r.groupby(["Secteur", "Force"], observed=False).size().reset_index(name="Heures")
    return px.bar_polar(agg, r="Heures", theta="Secteur", color="Force", category_orders={"Secteur": secteurs}, color_discrete_sequence=["#38bdf8", "#22c55e", "#f59e0b", "#ef4444"], title="Rose des vents prévues (48h)")

base_terrains, statut_base = charger_terrains(26)

# FILTRE_STRICT_AERO_ULM : exclure tous les FR-xxxx, hélistations et hôpitaux
for _var_nom in ["TERRAIN_DB", "terrains", "AERODROMES", "base_terrains"]:
    if _var_nom in globals() and isinstance(globals()[_var_nom], dict):
        globals()[_var_nom] = {
            _k: _v for _k, _v in globals()[_var_nom].items()
            if not str(_k).upper().startswith("FR-")
            and "-" not in str(_k)
            and not re.search(r"(H[ÉE]LISTATION|H[ÉE]LIPORT|H[ÉE]LISURFACE|H[ÉE]LICO|HELIPAD|H[ÔO]PITAL|HOPITAL|CHU|CHR|CLINIQUE|SAMU|SMUR)", str(_v), re.I)
        }

st.sidebar.caption(statut_base)
filtre = st.sidebar.text_input("🔍 Filtrer (OACI, nom, ULM...)", value="")
codes_filtres = [c for c, (_, _, nom, _) in sorted(base_terrains.items()) if filtre.lower() in c.lower() or filtre.lower() in nom.lower()] or sorted(base_terrains.keys())
oaci = st.sidebar.selectbox("Sélectionner le terrain", codes_filtres, format_func=lambda c: f"{c} — {base_terrains[c]}", index=codes_filtres.index("LFRC") if "LFRC" in codes_filtres else 0)
lat, lon, nom, pistes = base_terrains[oaci]
if not pistes or pistes[0][1] == -1:
    _p_dyn = completer_pistes_aip(oaci, lat, lon)
    if _p_dyn:
        pistes = _p_dyn
st.subheader(f"🛫 {oaci} — {nom} ({lat:.4f}° N, {lon:.4f}° E)")
_l1, _l2 = calc_nuit_aero(lat, lon)
st.info(f'{_l1}  \n{_l2}')

options_qfu = {}
for lp, q1, q2 in pistes:
    noms = lp.split("/") if "/" in lp else [f"{int(round(q1/10)) or 36:02d}", f"{int(round(q2/10)) or 36:02d}"]
    options_qfu[f"Piste {noms[0]} (QFU {q1:03d}°) [{lp}]"] = q1
    options_qfu[f"Piste {noms[-1]} (QFU {q2:03d}°) [{lp}]"] = q2
options_qfu["Saisie manuelle QFU (°)"] = -1

choix_piste = st.sidebar.selectbox(
    "🧭 Piste en service (QFU)",
    list(options_qfu.keys()),
    key=f"piste_{oaci}"
)

if options_qfu[choix_piste] == -1:
    qfu = st.sidebar.number_input("QFU manuel (°)", 0, 360, 280)
else:
    qfu = options_qfu[choix_piste]


@st.cache_data(ttl=86400, show_spinner=False)
def _altitude_terrain_ft(lat, lon):
    try:
        r = requests.get(f"https://open-meteo.com{lat:.4f}&longitude={lon:.4f}", timeout=6)
        if r.status_code == 200:
            ev = r.json().get("elevation", [])
            if isinstance(ev, list) and len(ev) > 0 and ev[0] is not None:
                return int(round(float(ev[0]) * 3.28084))
    except Exception:
        pass
    return 0

def _calc_da_et_givrage(lat, lon, temp_txt, qnh_txt):
    import re as _re_da
    elev_ft = _altitude_terrain_ft(lat, lon)
    nums_t = _re_da.findall(r"(-?\d+(?:[.,]\d+)?)", str(temp_txt))
    oat = float(nums_t[0].replace(",", ".")) if len(nums_t) >= 1 else None
    dew = float(nums_t[1].replace(",", ".")) if len(nums_t) >= 2 else None
    mq = _re_da.search(r"(\d{3,4}(?:[.,]\d+)?)", str(qnh_txt))
    qnh = float(mq.group(1).replace(",", ".")) if mq else 1013.25
    if qnh < 900 or qnh > 1060:
        qnh = 1013.25

    alt_pression = elev_ft + (1013.25 - qnh) * 28.0
    if oat is not None:
        t_isa = 15.0 - 1.98 * (elev_ft / 1000.0)
        ecart_isa = oat - t_isa
        da_ft = int(round(alt_pression + 120.0 * ecart_isa))
        surcroit_roulage = max(0, int(round((da_ft - elev_ft) / 1000.0 * 10.0)))
        isa_str = f"ISA {ecart_isa:+.0f}°C"
        roul_str = f" | Roulage +{surcroit_roulage}%" if surcroit_roulage >= 5 else " | Perf. nominales"
    else:
        da_ft = int(round(alt_pression))
        isa_str = "ISA n/d"
        roul_str = ""

    if da_ft >= 4500:
        da_col, da_bg, da_bd, da_ico = "#991b1b", "#fee2e2", "#ef4444", "🔴"
    elif da_ft >= 2000:
        da_col, da_bg, da_bd, da_ico = "#9a3412", "#ffedd5", "#f97316", "🟠"
    else:
        da_col, da_bg, da_bd, da_ico = "#166534", "#dcfce7", "#22c55e", "🟢"

    da_titre = f"{da_ft:,} ft".replace(",", " ")
    da_sub = f"Alt. terrain : {elev_ft} ft ({isa_str}{roul_str})"

    if oat is not None and dew is not None:
        spread = oat - dew
        if (0.0 <= oat <= 20.0 and spread <= 4.0) or (-5.0 <= oat <= 15.0 and spread <= 2.5):
            giv_lvl = "FORT (tous régimes)"
            giv_sub = f"OAT {oat:.0f}°C / Pt rosée {dew:.0f}°C (écart {spread:.0f}°C) — Réchauffe carbu !"
            giv_col, giv_bg, giv_bd, giv_ico = "#991b1b", "#fee2e2", "#ef4444", "🔴"
        elif (-5.0 <= oat <= 25.0 and spread <= 8.0) or (0.0 <= oat <= 28.0 and spread <= 5.0):
            giv_lvl = "MODÉRÉ (croisière / descente)"
            giv_sub = f"OAT {oat:.0f}°C / Pt rosée {dew:.0f}°C (écart {spread:.0f}°C) — Surveiller RPM"
            giv_col, giv_bg, giv_bd, giv_ico = "#9a3412", "#ffedd5", "#f97316", "🟠"
        else:
            giv_lvl = "FAIBLE / NUL"
            giv_sub = f"OAT {oat:.0f}°C / Pt rosée {dew:.0f}°C (écart {spread:.0f}°C)"
            giv_col, giv_bg, giv_bd, giv_ico = "#166534", "#dcfce7", "#22c55e", "🟢"
    else:
        giv_lvl = "Non déterminé"
        giv_sub = "Température ou point de rosée absent"
        giv_col, giv_bg, giv_bd, giv_ico = "#334155", "#f1f5f9", "#cbd5e1", "⚪"

    return (da_titre, da_sub, da_col, da_bg, da_bd, da_ico), (giv_lvl, giv_sub, giv_col, giv_bg, giv_bd, giv_ico)

st_ref, dist = station_proche(oaci, lat, lon)
st.markdown(f"**Station METAR/TAF de référence :** `{st_ref}`" + (f" (à {dist} km)" if dist > 0 else " (sur place)"))
from concurrent.futures import ThreadPoolExecutor as _TPE_init
with _TPE_init(max_workers=2) as _ex_init:
    _f_mt = _ex_init.submit(get_metar_taf, st_ref)
    _f_ar = _ex_init.submit(get_arome, lat, lon)
    metar, taf = _f_mt.result()
    df_ar = None
    try:
        df_ar = _f_ar.result()
        df_ar["Travers QFU (kt)"] = [list(calcul_vent_piste(d, v, qfu)).pop(1) if pd.notna(d) else 0.0 for d, v in zip(df_ar["Dir (°)"], df_ar["Vent (kt)"])]
    except Exception as e:
        st.error(f"Erreur AROME : {e}")

maintenant = pd.Timestamp.now(tz="Europe/Paris").tz_localize(None).floor("h")
dir_s, vit_s, gst_s, src_v = 220, 10.0, 10.0, "Simulation"

if metar:
    st.success(f"**METAR :** `{metar}`")
    v_txt, p_txt, c_txt, spd, gst, dv, _ = decoder_bulletin(metar)
    temp_txt, qnh_txt, vis_txt = extraire_temp_qnh(metar)
    def _badge_vfr_vis_plaf(v_str, p_str):
        import re as _re_vp
        vu = str(v_str).upper()
        if "CAVOK" in vu or "10 KM" in vu or "> 10" in vu or "9999" in vu:
            c_vis, bg_vis, bd_vis, ico_vis = "#166534", "#dcfce7", "#22c55e", "🟢"
        else:
            mv = _re_vp.search(r"(\d+(?:[.,]\d+)?)\s*(KM|M)?", vu)
            val_m = 10000
            if mv:
                num_v = float(mv.group(1).replace(",", "."))
                unit_v = mv.group(2) or ("KM" if num_v <= 20 else "M")
                val_m = num_v * 1000 if unit_v == "KM" else num_v
            if val_m < 5000:
                c_vis, bg_vis, bd_vis, ico_vis = "#991b1b", "#fee2e2", "#ef4444", "🔴"
            elif val_m < 8000:
                c_vis, bg_vis, bd_vis, ico_vis = "#9a3412", "#ffedd5", "#f97316", "🟠"
            else:
                c_vis, bg_vis, bd_vis, ico_vis = "#166534", "#dcfce7", "#22c55e", "🟢"
        pu = str(p_str).upper()
        mp = _re_vp.search(r"(\d{3,5})\s*FT", pu)
        if not mp or "AUCUN" in pu or "CAVOK" in pu or "NSC" in pu or "NCD" in pu or pu.strip() in ("-", "N/A", "NONE"):
            c_plaf, bg_plaf, bd_plaf, ico_plaf = "#166534", "#dcfce7", "#22c55e", "🟢"
        else:
            ft_v = int(mp.group(1))
            if ft_v < 1500:
                c_plaf, bg_plaf, bd_plaf, ico_plaf = "#991b1b", "#fee2e2", "#ef4444", "🔴"
            elif ft_v < 3000:
                c_plaf, bg_plaf, bd_plaf, ico_plaf = "#9a3412", "#ffedd5", "#f97316", "🟠"
            else:
                c_plaf, bg_plaf, bd_plaf, ico_plaf = "#166534", "#dcfce7", "#22c55e", "🟢"
        return (c_vis, bg_vis, bd_vis, ico_vis), (c_plaf, bg_plaf, bd_plaf, ico_plaf)
    (cv, bgv, bdv, icv), (cp, bgp, bdp, icp) = _badge_vfr_vis_plaf(vis_txt, p_txt)
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Vent au sol", v_txt)
    c2.markdown(f"<div style='background:{bgv};border:1.5px solid {bdv};border-radius:8px;padding:6px 10px;'><div style='font-size:12px;color:#334155;'>Visibilité</div><div style='font-size:20px;font-weight:700;color:{cv};'>{icv} {vis_txt}</div></div>", unsafe_allow_html=True)
    c3.markdown(f"<div style='background:{bgp};border:1.5px solid {bdp};border-radius:8px;padding:6px 10px;'><div style='font-size:12px;color:#334155;'>Plafond (BKN/OVC)</div><div style='font-size:20px;font-weight:700;color:{cp};'>{icp} {p_txt}</div></div>", unsafe_allow_html=True)
    c4.metric("Couches nuageuses", c_txt)
    c5.metric("Temp. / Pt Rosée", temp_txt)
    c6.metric("Pression (QNH)", qnh_txt)
    (da_t, da_s, da_c, da_bg, da_bd, da_ic), (gv_t, gv_s, gv_c, gv_bg, gv_bd, gv_ic) = _calc_da_et_givrage(lat, lon, temp_txt, qnh_txt)
    ca1, ca2 = st.columns(2)
    ca1.markdown(f"<div style='background:{da_bg};border:1.5px solid {da_bd};border-radius:8px;padding:8px 12px;margin-top:6px;'><div style='font-size:12px;color:#334155;'>⛰️ Altitude-Densité (Performances décollage / montée)</div><div style='font-size:19px;font-weight:700;color:{da_c};'>{da_ic} {da_t}</div><div style='font-size:12px;color:#475569;'>{da_s}</div></div>", unsafe_allow_html=True)
    ca2.markdown(f"<div style='background:{gv_bg};border:1.5px solid {gv_bd};border-radius:8px;padding:8px 12px;margin-top:6px;'><div style='font-size:12px;color:#334155;'>❄️ Risque de Givrage Carburateur (Abaque T / Td)</div><div style='font-size:19px;font-weight:700;color:{gv_c};'>{gv_ic} {gv_t}</div><div style='font-size:12px;color:#475569;'>{gv_s}</div></div>", unsafe_allow_html=True)
    dir_s = dv if dv is not None else dir_s
    vit_s = float(spd) if dv is not None else vit_s
    gst_s = float(gst) if dv is not None else gst_s
    src_v = f"METAR {st_ref}" if dv is not None else src_v
elif df_ar is not None and not df_ar.empty:
    ligne_now = df_ar[df_ar["Heure"] == maintenant]
    row_ref = (ligne_now if not ligne_now.empty else df_ar).head(1).squeeze()
    dir_s, vit_s, gst_s, src_v = int(row_ref["Dir (°)"]), float(row_ref["Vent (kt)"]), float(row_ref["Rafales (kt)"]), f"AROME ({maintenant.strftime('%H:%M')})"

st.divider()
col_piste, col_rose = st.columns(2)
col_piste.subheader(f"🧭 Vent de Travers — Piste QFU {qfu:03d}°")
vf, vt, cote = calcul_vent_piste(dir_s, vit_s, qfu)
_, vt_raf, _ = calcul_vent_piste(dir_s, gst_s, qfu)
m1, m2, m3 = col_piste.columns(3)
m1.metric(f"Travers ({src_v})", f"{vt} kt ({cote})")
m2.metric("Travers rafales", f"{vt_raf} kt ({cote})")
m3.metric("Face / Arrière", f"{abs(vf)} kt ({'Face' if vf >= 0 else 'ARRIÈRE ⚠️'})")
col_piste.plotly_chart(dessiner_piste_vent(qfu, dir_s, vit_s, gst_s), use_container_width=True)
if df_ar is not None: col_rose.plotly_chart(dessiner_rose_vents(df_ar), use_container_width=True)

if taf: st.divider(); st.subheader(f"📋 Prévisions TAF — {st_ref}"); st.info(f"**TAF :** `{taf}`")

def dessiner_plafonds_nuages(df_a):
    import plotly.graph_objects as go
    fig = go.Figure()

    # Ciel dégradé réaliste + sol vert
    fig.add_hrect(y0=0, y1=1500, fillcolor="rgba(254, 226, 226, 0.42)", line_width=0)
    fig.add_hrect(y0=1500, y1=3000, fillcolor="rgba(254, 243, 199, 0.32)", line_width=0)
    fig.add_hrect(y0=3000, y1=10000, fillcolor="rgba(186, 230, 253, 0.38)", line_width=0)
    fig.add_hrect(y0=-400, y1=0, fillcolor="#15803d", line_width=0)
    fig.add_hline(y=1500, line_dash="dash", line_color="#ef4444", line_width=1.2, annotation_text="1 500 ft (VFR min)", annotation_position="top left", annotation_font=dict(color="#b91c1c", size=11))
    fig.add_hline(y=3000, line_dash="dot", line_color="#d97706", line_width=1.2, annotation_text="3 000 ft", annotation_position="top left", annotation_font=dict(color="#b45309", size=11))

    now_h = pd.Timestamp.now(tz="Europe/Paris").tz_localize(None).floor("h")
    if now_h in list(df_a["Heure"]):
        fig.add_vline(x=now_h, line_width=2, line_dash="solid", line_color="#eab308")

    # Travail sur un index numérique pour tracer des courbes SVG parfaitement proportionnées
    sub = df_a.iloc[::2].reset_index(drop=True)
    n = len(sub)
    xs_idx, ys_h, hovers = [], [], []

    for i, r in sub.iterrows():
        h = r["Heure"]
        plaf = r["Plafond est. (ft)"]
        nb = float(r["Nuages bas (%)"]) if pd.notna(r["Nuages bas (%)"]) else 0.0
        xs_idx.append(i)

        if pd.isna(plaf) or nb < 15:
            y_sun = 8200
            ys_h.append(y_sun)
            hovers.append(f"<b>{h:%d/%m %H:%M}</b><br>☀️ Ciel dégagé / CAVOK")
            fig.add_trace(go.Scatter(
                x=[i], y=[y_sun],
                mode="text",
                text=["\u2600"],
                textposition="middle center",
                textfont=dict(size=28, color="#f59e0b"),
                hoverinfo="skip",
                showlegend=False
            ))
        else:
            y0 = min(max(float(plaf), 450.0), 9000.0)
            ys_h.append(y0 + 350)
            hovers.append(f"<b>{h:%d/%m %H:%M}</b><br>☁️ Plafond : <b>{int(plaf)} ft</b><br>Nébulosité basse : <b>{int(nb)}%</b>")

            # Largeur et hauteur du nuage SVG selon la nébulosité (%)
            w = 0.28 + (nb / 100.0) * 0.24
            ht = 520 + (nb / 100.0) * 420
            c_fill = "rgba(254, 202, 202, 0.95)" if y0 < 1500 else ("rgba(254, 240, 138, 0.95)" if y0 < 3000 else "rgba(255, 255, 255, 0.96)")
            c_line = "#dc2626" if y0 < 1500 else ("#d97706" if y0 < 3000 else "#64748b")

            # Silhouette SVG cumulus continue (base plate en y0, 3 lobes arrondis au sommet)
            path_svg = (
                f"M {i - w*0.75:.3f},{y0:.1f} "
                f"C {i - w*1.15:.3f},{y0:.1f} {i - w*1.15:.3f},{y0 + ht*0.58:.1f} {i - w*0.62:.3f},{y0 + ht*0.62:.1f} "
                f"C {i - w*0.52:.3f},{y0 + ht*1.08:.1f} {i + w*0.18:.3f},{y0 + ht*1.12:.1f} {i + w*0.36:.3f},{y0 + ht*0.68:.1f} "
                f"C {i + w*0.98:.3f},{y0 + ht*0.72:.1f} {i + w*1.12:.3f},{y0:.1f} {i + w*0.72:.3f},{y0:.1f} Z"
            )
            fig.add_shape(type="path", path=path_svg, fillcolor=c_fill, line=dict(color=c_line, width=1.8))
            fig.add_annotation(x=i, y=y0 - 440, text=f"<b>{int(plaf)} ft</b>", showarrow=False, font=dict(size=10, color=c_line))

    fig.add_trace(go.Scatter(x=xs_idx, y=ys_h, mode="markers", marker=dict(size=32, opacity=0), hovertext=hovers, hoverinfo="text", showlegend=False))

    step_lbl = max(1, n // 8)
    tick_vals = list(range(0, n, step_lbl))
    tick_texts = [sub.loc[idx, "Heure"].strftime("%d/%m %Hh") for idx in tick_vals]
    fig.update_xaxes(title="Heure locale (Europe/Paris)", range=[-0.8, n - 0.2], tickvals=tick_vals, ticktext=tick_texts, gridcolor="rgba(148,163,184,0.18)")
    fig.update_yaxes(title="Altitude (ft)", range=[-400, 10000], dtick=1500, gridcolor="rgba(148,163,184,0.22)")
    fig.update_layout(title="☁️ AROME : Coupe verticale de l'atmosphère & plafonds nuageux (ft)", height=410, plot_bgcolor="#e0f2fe", paper_bgcolor="white", margin=dict(l=20, r=20, t=50, b=25))
    return fig


def afficher_arome_complet(df_a, heure_now, code_oaci, nom_terrain):
    st.divider()
    st.subheader(f"📈 Prévisions Météo-France AROME (1,3 km) — {code_oaci} ({nom_terrain})")
    g1, g2 = st.columns(2)
    g1.plotly_chart(px.line(df_a, x="Heure", y=["Vent (kt)", "Rafales (kt)", "Travers QFU (kt)"], title="AROME : Vent, Rafales & Travers piste (kt)"), use_container_width=True)
    with g2:
        st.markdown("**🗓️ Frise Horaire Décisionnelle VFR (24h — AROME)**")
        _df24 = df_a[df_a["Heure"] >= heure_now].head(24).copy()
        if _df24.empty:
            _df24 = df_a.head(24).copy()
        _html_rows = []
        for _, _rw in _df24.iterrows():
            _hr = _rw["Heure"].strftime("%d/%m %Hh")
            _pl = _rw["Plafond est. (ft)"]
            _vk = float(_rw["Visibilité (km)"]) if pd.notna(_rw.get("Visibilité (km)")) else 10.0
            _vt = float(_rw["Vent (kt)"]) if pd.notna(_rw["Vent (kt)"]) else 0.0
            _rf = float(_rw["Rafales (kt)"]) if pd.notna(_rw["Rafales (kt)"]) else _vt; _dir = float(_rw["Dir (°)"]) if pd.notna(_rw.get("Dir (°)")) else None; _rot = int(round(_dir)) if _dir is not None else 0; _fl = f"<svg title='Provenance : {_rot:03d}°' width='15' height='15' viewBox='0 0 24 24' style='vertical-align:middle;margin-left:5px;transform:rotate({_rot}deg);'><path d='M9 2h6v10h5l-8 10-8-10h5z' fill='currentColor'/></svg>" if _dir is not None else ""
            _tr = float(_rw["Travers QFU (kt)"]) if pd.notna(_rw["Travers QFU (kt)"]) else 0.0
            _pr = float(_rw["Pluie (mm)"]) if pd.notna(_rw.get("Pluie (mm)")) else 0.0

            # Évaluation VFR / Marginal / No-Go (basée uniquement sur Plafond, Visibilité et Pluie)
            _red = (pd.notna(_pl) and _pl < 1500) or (_vk < 5.0) or (_pr >= 1.5)
            _org = (pd.notna(_pl) and _pl < 3000) or (_vk < 8.0) or (_pr > 0.1)
            if _red:
                _bg, _col, _vrd = "#fee2e2", "#991b1b", "🔴 NO-GO"
            elif _org:
                _bg, _col, _vrd = "#ffedd5", "#9a3412", "🟠 VIGIL."
            else:
                _bg, _col, _vrd = "#dcfce7", "#166534", "🟢 VFR"

            _pl_s = f"{int(_pl)} ft" if pd.notna(_pl) else "CAVOK"
            _vk_s = "> 10 km" if _vk >= 10 else f"{_vk:.1f} km"
            _pr_s = f"{_pr:.1f} mm 🌧️" if _pr >= 0.2 else "—"
            _html_rows.append(
                f"<tr style='background:{_bg};color:{_col};border-bottom:1px solid #e2e8f0;font-size:12.5px;'>"
                f"<td style='padding:4px 6px;font-weight:600;white-space:nowrap;'>{_hr}</td>"
                f"<td style='padding:4px 6px;font-weight:700;white-space:nowrap;'>{_vrd}</td>"
                f"<td style='padding:4px 6px;text-align:right;'>{_pl_s}</td>"
                f"<td style='padding:4px 6px;text-align:right;'>{_vk_s}</td>"
                f"<td style='padding:4px 6px;text-align:right;'>{int(round(_vt))}/{int(round(_rf))} kt {_fl}</td>"
                f"<td style='padding:4px 6px;text-align:right;font-weight:600;'>{int(round(_tr))} kt</td>"
                f"<td style='padding:4px 6px;text-align:right;'>{_pr_s}</td>"
                f"</tr>"
            )
        _table_html = (
            "<div style='max-height:335px;overflow-y:auto;border:1px solid #cbd5e1;border-radius:8px;background:white;'>"
            "<table style='width:100%;border-collapse:collapse;font-family:sans-serif;'>"
            "<thead style='position:sticky;top:0;background:#1e293b;color:white;font-size:11.5px;'>"
            "<tr>"
            "<th style='padding:5px 6px;text-align:left;'>Heure</th>"
            "<th style='padding:5px 6px;text-align:left;'>Verdict</th>"
            "<th style='padding:5px 6px;text-align:right;'>Plafond</th>"
            "<th style='padding:5px 6px;text-align:right;'>Visi</th>"
            "<th style='padding:5px 6px;text-align:right;'>Vent/Raf</th>"
            "<th style='padding:5px 6px;text-align:right;'>Travers</th>"
            "<th style='padding:5px 6px;text-align:right;'>Pluie</th>"
            "</tr></thead><tbody>" + "".join(_html_rows) + "</tbody></table></div>"
        )
        st.markdown(_table_html, unsafe_allow_html=True)
    st.plotly_chart(dessiner_plafonds_nuages(df_a), use_container_width=True)
    style_df = df_a.style.apply(lambda r: ["background-color: #fef08a; font-weight: bold; color: #1e293b"] * len(r) if r["Heure"] == heure_now else [""] * len(r), axis=1)
    st.caption(f"🟡 Créneau horaire actuel surligné en jaune (**{heure_now.strftime('%d/%m %H:%M')}**, heure de Paris).")
    st.dataframe(style_df.format({"Vent (kt)": "{:.1f}", "Rafales (kt)": "{:.1f}", "Travers QFU (kt)": "{:.1f}", "Dir (°)": "{:.0f}", "Nuages bas (%)": "{:.0f}", "Nuages moy (%)": "{:.0f}", "Nuages hauts (%)": "{:.0f}", "Plafond est. (ft)": "{:.0f}", "Visibilité (km)": "{:.1f}", "Pluie (mm)": "{:.1f}"}, na_rep="-"), use_container_width=True)

if df_ar is not None: afficher_arome_complet(df_ar, maintenant, oaci, nom)

st.divider()
import base64

@st.cache_data(ttl=86400, show_spinner=False)
def charger_pdf_vac_sia(code_oaci):
    hote_sia = "".join(["www.", "sia.", "aviation-civile.", "gouv.fr"])
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    cycles = ["eAIP_29_OCT_2026", "eAIP_26_NOV_2026", "eAIP_01_OCT_2026"]
    try:
        r_acc = requests.get(f"https://{hote_sia}/", headers=headers, timeout=3, verify=False)
        for m in re.findall(r'(eAIP_\d{2}_[A-Z]{3}_\d{4})', r_acc.text):
            if m not in cycles:
                cycles.insert(0, m)
    except Exception:
        pass

    for cyc in cycles:
        u = f"https://{hote_sia}/media/dvd/{cyc}/Atlas-VAC/PDF_AIPparSSection/VAC/AD/AD-2.{code_oaci}.pdf"
        try:
            rp = requests.get(u, headers=headers, timeout=3, verify=False)
            if rp.status_code == 200 and rp.content[:4] == b"%PDF":
                return rp.content
        except Exception:
            pass
    return None

@st.cache_data(ttl=86400, show_spinner=False)
def charger_pdf_basulm(code_terrain):
    hote_ulm = "".join(["basulm.", "ffplum.", "fr"])
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    try:
        r_ulm = requests.get(f"https://{hote_ulm}/PDF/{code_terrain}.pdf", headers=headers, timeout=3, verify=False)
        if r_ulm.status_code == 200 and r_ulm.content[:4] == b"%PDF":
            return r_ulm.content
    except Exception:
        pass
    return None



def decoder_notam_fr(texte_brut):
    dico = {
        "RWY": "Piste", "TWY": "Voie de circulation", "APRON": "Aire de trafic",
        "CLSD": "FERMÉE", "WIP": "Travaux en cours", "PJE": "Parachutage",
        "AEROBATICS": "Voltige aérienne", "MODEL FLYING": "Aéromodélisme",
        "AD": "Aérodrome", "ATS": "Services de la circulation aérienne",
        "AFIS": "Service AFIS", "TWR": "Tour de contrôle", "APP": "Approche",
        "LGT": "Balisage lumineux", "U/S": "Hors service", "AVBL": "Disponible",
        "NOT AVBL": "Non disponible", "EXC": "Sauf", "BTN": "Entre",
        "FM": "À partir de", "TIL": "Jusqu'à", "DLY": "Quotidiennement",
        "HJ": "De jour (lever au coucher du soleil)", "HN": "De nuit",
        "PPR": "Autorisation préalable requise (PPR)", "OBST": "Obstacle",
        "CRANE": "Grue", "ERECTED": "Érigé", "LGTD": "Balisé",
        "SFC": "Sol", "GND": "Sol", "AMSL": "Altitude mer", "AGL": "Hauteur sol",
        "ACT": "Actif", "DEACT": "Désactivé", "AUTH": "Autorisé",
        "PROHIBITED": "INTERDIT", "RESTRICTED": "Réglementé", "CAUTION": "PRUDENCE"
    }
    trad = texte_brut
    for k, v in sorted(dico.items(), key=lambda x: -len(x)):
        trad = re.sub(rf"\b{re.escape(k)}\b", f"{v} ({k})", trad)
    return trad

def traduire_notam_fr(texte_raw):
    m_b = re.search(r"\bB\)\s*(\d{10})", texte_raw)
    m_c = re.search(r"\bC\)\s*(\d{10}|PERM)", texte_raw)
    m_e = re.search(r"\bE\)\s*(.*)", texte_raw, flags=re.DOTALL)

    val = ""
    if m_b:
        b = m_b.group(1)
        deb = f"{b[4:6]}/{b[2:4]}/20{b[0:2]} à {b[6:8]}h{b[8:10]} UTC"
        if m_c:
            c = m_c.group(1)
            fin = "PERMANENT" if c == "PERM" else f"{c[4:6]}/{c[2:4]}/20{c[0:2]} à {c[6:8]}h{c[8:10]} UTC"
            val = f"📅 Du {deb} au {fin}\n\n"
        else:
            val = f"📅 À partir du {deb}\n\n"

    corps = m_e.group(1).strip() if m_e else texte_raw.strip()

    abrev_en = [
        (r"\bWDI\b", "wind direction indicator"),
        (r"\bU/S\b", "unserviceable"),
        (r"\bNOT AVBL\b", "not available"),
        (r"\bAVBL\b", "available"),
        (r"\bOPR\b", "operating"),
        (r"\bPSN\b", "position"),
        (r"\bELEV\b", "elevation"),
        (r"\bRWY\b", "runway"),
        (r"\bTWY\b", "taxiway"),
        (r"\bCLSD\b", "closed"),
        (r"\bWIP\b", "work in progress"),
        (r"\bPJE\b", "parachute jumping exercise"),
        (r"\bLGT\b", "lighting"),
        (r"\bLGTD\b", "lighted"),
        (r"\bUNLGTD\b", "unlighted"),
        (r"\bOBST\b", "obstacle"),
        (r"\bPPR\b", "prior permission required"),
        (r"\bEXC\b", "except"),
        (r"\bBTN\b", "between"),
        (r"\bDLY\b", "daily"),
        (r"\bFM\b", "from"),
        (r"\bTIL\b", "until"),
        (r"\bTKOF\b", "takeoff"),
        (r"\bLDG\b", "landing"),
        (r"\bAPCH\b", "approach"),
        (r"\bPROC\b", "procedure"),
        (r"\bREF AIP\b", "reference AIP"),
    ]
    texte_en = re.sub(r"\s+", " ", corps)
    for pat, rep in abrev_en:
        texte_en = re.sub(pat, rep, texte_en, flags=re.IGNORECASE)

    try:
        u_mm = "/".join(["https:/", "api.mymemory.translated.net", "get"])
        r_mm = requests.get(
            u_mm,
            params={"q": texte_en[:480], "langpair": "en|fr"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=3,
            verify=False
        )
        if r_mm.status_code == 200:
            trad_fr = r_mm.json().get("responseData", {}).get("translatedText", "").strip()
            if trad_fr and trad_fr.upper() != texte_en[:480].upper():
                return f"{val}🇫🇷 {trad_fr}\n\n— Texte original OACI —\n{corps}"
    except Exception:
        pass

    return val + corps

def _coords_depuis_ligne_q(txt):
    m = re.search(r"(\d{4})([NS])(\d{5})([EW])", txt)
    if not m: return None
    lat = (int(m.group(1)[:2]) + int(m.group(1)[2:]) / 60.0) * (-1 if m.group(2) == "S" else 1)
    lon = (int(m.group(3)[:3]) + int(m.group(3)[3:]) / 60.0) * (-1 if m.group(4) == "W" else 1)
    return lat, lon

def _dist_nm(la1, lo1, la2, lo2):
    import math
    p1, p2, dp, dl = map(math.radians, [la1, la2, la2 - la1, lo2 - lo1])
    return 6880.13 * math.asin(math.sqrt(math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2))

def _fmt_oaci_ll(lat, lon):
    ns, ew = ("N" if lat >= 0 else "S"), ("E" if lon >= 0 else "W")
    ala, alo = abs(float(lat)), abs(float(lon))
    dl, ml = int(ala), int(round((ala - int(ala)) * 60))
    if ml == 60: dl += 1; ml = 0
    dg, mg = int(alo), int(round((alo - int(alo)) * 60))
    if mg == 60: dg += 1; mg = 0
    return f"{dl:02d}{ml:02d}{ns}", f"{dg:03d}{mg:02d}{ew}"

def _coords_terrain(oaci):
    for k in ("terrains", "df_terrains", "bases", "aerodromes", "CATALOGUE"):
        obj = globals().get(k)
        if isinstance(obj, dict) and oaci in obj and isinstance(obj[oaci], dict):
            la, lo = obj[oaci].get("lat") or obj[oaci].get("latitude"), obj[oaci].get("lon") or obj[oaci].get("longitude")
            if la is not None and lo is not None: return float(la), float(lo)
        elif hasattr(obj, "iterrows"):
            for _, r in obj.iterrows():
                if oaci in [str(v).strip().upper() for v in r.values]:
                    la, lo = r.get("lat") or r.get("latitude"), r.get("lon") or r.get("longitude")
                    if la is not None and lo is not None: return float(la), float(lo)
    return None

def _parse_sofia_msg(msg_str):
    import json
    res = []
    try:
        data = json.loads(msg_str) if isinstance(msg_str, str) else msg_str
        def walk(o):
            if isinstance(o, dict):
                if "itemE" in o and isinstance(o.get("itemE"), str):
                    s = o.get("series") or o.get("serie") or "N"
                    n = o.get("number") or 0
                    y = str(o.get("year") or "26")[-2:]
                    num = f"{s}{int(n):04d}/{y}" if str(n).isdigit() and int(n) > 0 else "NOTAM SIA"
                    ql = o.get("qLine") if isinstance(o.get("qLine"), dict) else {}
                    traf = str(ql.get("traffic") or "")
                    coords = str(o.get("coordinates") or "")
                    item_a = str(o.get("itemA") or o.get("sectionCode") or "")
                    ml = o.get("multiLanguage") if isinstance(o.get("multiLanguage"), dict) else {}
                    texte_fr = (ml.get("itemE") or o.get("itemE") or "").strip()
                    deb = str(o.get("startValidityFormat") or "").strip()
                    fin = str(o.get("endValidityFormat") or "").strip()
                    val = f" (Du {deb} au {fin} UTC)" if (deb and fin) else ""
                    res.append({
                        "num": num,
                        "traffic": traf,
                        "itemA": item_a.upper(),
                        "coords": coords.upper(),
                        "texte": f"{texte_fr}{val}"
                    })
                for v in o.values(): walk(v)
            elif isinstance(o, list):
                for it in o: walk(it)
        walk(data)
    except Exception:
        pass
    return res

@st.cache_data(ttl=900, show_spinner=False)
def _fetch_notams_cached(oaci, lat, lon, _v=40):
    import base64, uuid
    from datetime import datetime, timezone
    from concurrent.futures import ThreadPoolExecutor
    hdr = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json, text/javascript, */*; q=0.01"
    }
    excl = ("PROC APCH IFR", "RNP RWY", "ILS RWY", "LNAV/VNAV", "LPV :", "MINIMUM TKOF", "RVR=", "APCH MINIMA", "SID ", "STAR ", "RNAV", "VOR RWY", "NDB RWY")
    out, vus = [], set()
    host_s = base64.b64decode("c29maWEtYnJpZWZpbmcuYXZpYXRpb24tY2l2aWxlLmdvdXYuZnI=").decode()

    def _query_sofia(traf):
        res_local = []
        try:
            sess = requests.Session()
            sess.headers.update(hdr)
            sess.get(f"https://{host_s}/sofia/pages/notamsearchaero.html", timeout=6, verify=False)
            vf = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z")
            r1 = sess.post(f"https://{host_s}/sofia", data=[
                (":operation", "postAeroPibRequest"),
                ("valid_from", vf),
                ("duration", "21600"),
                ("traffic", traf),
                ("aero[]", oaci),
                ("uuid", str(uuid.uuid4())),
                ("isFromSofia", "true")
            ], timeout=12, verify=False)
            if r1.status_code == 200 and r1.text.strip().startswith("{"):
                res_local.extend(_parse_sofia_msg(r1.json().get("status.message", "")))
            if lat is not None and lon is not None:
                la_o, lo_o = _fmt_oaci_ll(lat, lon)
                r2 = sess.post(f"https://{host_s}/sofia", data=[
                    (":operation", "postAreaPibRequest"),
                    ("valid_from", vf),
                    ("duration", "21600"),
                    ("traffic", traf),
                    ("fl_lower", "0"),
                    ("fl_upper", "999"),
                    ("radius", "1"),
                    ("lat", la_o),
                    ("long", lo_o),
                    ("uuid", str(uuid.uuid4())),
                    ("isFromSofia", "true")
                ], timeout=12, verify=False)
                if r2.status_code == 200 and r2.text.strip().startswith("{"):
                    for it in _parse_sofia_msg(r2.json().get("status.message", "")):
                        qg = _coords_depuis_ligne_q(it["coords"])
                        if (oaci in it["itemA"]) or (oaci in it["texte"].upper()) or (qg and _dist_nm(lat, lon, qg[0], qg[1]) <= 1.0):
                            res_local.append(it)
        except Exception:
            pass
        return res_local

    with ThreadPoolExecutor(max_workers=2) as ex:
        f_v = ex.submit(_query_sofia, "V")
        f_i = ex.submit(_query_sofia, "I")
        items = f_v.result() + f_i.result()

    for it in items:
        if any(w in it["texte"].upper() for w in excl):
            continue
        if it["num"] not in vus and it["num"] != "NOTAM SIA":
            vus.add(it["num"])
            out.append((it["num"], it["texte"]))
    if not out and oaci and len(oaci) == 4:
        errs = []
        # Source secours 1 : Autorouter Public NOTAM API (compatible serveurs cloud)
        try:
            u_ar = base64.b64decode("aHR0cHM6Ly9hcGkuYXV0b3JvdXRlci5hZXJvL3YxLjAvcGliL25vdGFt").decode()
            r_ar = requests.get(u_ar, params={"itemas": oaci}, headers={"User-Agent": hdr["User-Agent"], "Accept": "application/json"}, timeout=10)
            if r_ar.status_code == 200:
                js_ar = r_ar.json()
                rows = js_ar.get("rows", []) if isinstance(js_ar, dict) else (js_ar if isinstance(js_ar, list) else [])
                for it in rows:
                    raw = it.get("iteme") or it.get("raw") or it.get("text") or ""
                    if not raw or any(w in raw.upper() for w in excl): continue
                    s = it.get("series") or ""
                    n = it.get("number") or ""
                    y = str(it.get("year") or "")[-2:]
                    num = f"{s}{int(n):04d}/{y}" if str(n).isdigit() else (it.get("id") or "NOTAM")
                    if num not in vus:
                        vus.add(num)
                        txt = traduire_notam_fr(raw) if "traduire_notam_fr" in globals() else raw
                        out.append((num, txt))
            else:
                errs.append(f"Autorouter HTTP {r_ar.status_code}")
        except Exception as e1:
            errs.append(f"Autorouter err: {type(e1).__name__}")

        # Source secours 2 : FAA AIM API
        if not out:
            try:
                u_faa = base64.b64decode("aHR0cHM6Ly9ub3RhbXMuYWltLmZhYS5nb3Yvbm90YW1TZWFyY2gvc2VhcmNo").decode()
                r_faa = requests.post(u_faa, data={"searchType": 0, "designatorsForLocation": oaci, "notamType": "N"}, headers={"User-Agent": hdr["User-Agent"], "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}, timeout=10)
                if r_faa.status_code == 200 and r_faa.text.strip().startswith("{"):
                    for item in r_faa.json().get("notamList", []):
                        raw = item.get("icaoMessage") or item.get("traditionalMessageFrom4thWord") or ""
                        if not raw or any(w in raw.upper() for w in excl): continue
                        num = item.get("notamNumber") or "NOTAM FAA"
                        if num not in vus:
                            vus.add(num)
                            txt = traduire_notam_fr(raw) if "traduire_notam_fr" in globals() else raw
                            out.append((num, txt))
                else:
                    errs.append(f"FAA HTTP {r_faa.status_code}")
            except Exception as e2:
                errs.append(f"FAA err: {type(e2).__name__}")

        if not out and errs:
            out.append(("INFO RESEAU", "Sources NOTAM bloquees depuis ce serveur : " + " | ".join(errs)))
    return out

def recuperer_notams_direct(code_oaci, v_notam=20, lat=None, lon=None, _v=10):
    oaci = str(code_oaci).strip().upper()
    if not (len(oaci) == 4 and oaci.isalpha()):
        return []
    if lat is None or lon is None:
        c = _coords_terrain(oaci)
        if c: lat, lon = c
    res = _fetch_notams_cached(oaci, lat, lon, _v=10)
    if not res:
        _fetch_notams_cached.clear()
    return res


def afficher_vac_et_notam(code_oaci, nom_terrain):
    st.subheader(f"🗺️ Cartes VAC / BASULM, SOFIA-Briefing & NOTAM — {code_oaci} ({nom_terrain})")
    col_vac, col_notam = st.columns([1.4, 1])

    from concurrent.futures import ThreadPoolExecutor as _TPE_vac
    pdf_vac, pdf_ulm, _pre_notams = None, None, []
    _ex_vac = _TPE_vac(max_workers=3)
    _f_vac = _ex_vac.submit(charger_pdf_vac_sia, code_oaci) if (len(code_oaci) == 4 and code_oaci.isalpha()) else None
    _f_ulm = _ex_vac.submit(charger_pdf_basulm, code_oaci)
    _f_ntm = _ex_vac.submit(recuperer_notams_direct, code_oaci, 20) if (len(code_oaci) == 4 and code_oaci.isalpha()) else None
    try:
        pdf_vac = _f_vac.result(timeout=2) if _f_vac else None
        pdf_ulm = _f_ulm.result(timeout=2)
        _pre_notams = _f_ntm.result(timeout=2) if _f_ntm else []
    except Exception:
        pass
    _ex_vac.shutdown(wait=False)

    with col_vac:

        titres_onglets = []
        if pdf_vac:
            titres_onglets.append(f"📘 Carte VAC SIA ({code_oaci})")
        if pdf_ulm:
            titres_onglets.append(f"🪂 Fiche BASULM ({code_oaci})")
        if not pdf_vac and not pdf_ulm:
            titres_onglets.append(f"📄 Fiche Terrain ({code_oaci})")

        onglets = st.tabs(titres_onglets)
        idx = 0

        if pdf_vac:
            with onglets[idx]:
                b64_v = base64.b64encode(pdf_vac).decode("utf-8")
                st.markdown(f'<iframe src="data:application/pdf;base64,{b64_v}#view=FitH" width="100%" height="760" type="application/pdf"></iframe>', unsafe_allow_html=True)
                st.download_button(f"📥 Télécharger VAC SIA {code_oaci}", data=pdf_vac, file_name=f"VAC_{code_oaci}.pdf", mime="application/pdf")
            idx += 1

        if pdf_ulm:
            with onglets[idx]:
                b64_u = base64.b64encode(pdf_ulm).decode("utf-8")
                st.markdown(f'<iframe src="data:application/pdf;base64,{b64_u}#view=FitH" width="100%" height="760" type="application/pdf"></iframe>', unsafe_allow_html=True)
                st.download_button(f"📥 Télécharger Fiche BASULM {code_oaci}", data=pdf_ulm, file_name=f"BASULM_{code_oaci}.pdf", mime="application/pdf")
            idx += 1

        if not pdf_vac and not pdf_ulm:
            with onglets[idx]:
                st.info(f"Aucune fiche PDF publique trouvée automatiquement pour `{code_oaci}`.")
                st.link_button("🪂 Ouvrir le répertoire BASULM FFPLUM", "https://basulm." + "ffplum.fr/liste-des-terrains.html")
            idx += 1

        if st.button("🔄 Actualiser la carte VAC / BASULM (SIA)", key=f"btn_refresh_vac_{code_oaci}", use_container_width=True):
            charger_pdf_vac_sia.clear()
            charger_pdf_basulm.clear()
            st.rerun()

    with col_notam:
        st.markdown(f"**📢 NOTAM en vigueur — `{code_oaci}`**")
        if len(code_oaci) == 4 and code_oaci.isalpha():
            liste_notams = _pre_notams
            if liste_notams:
                st.caption(f"{len(liste_notams)} NOTAM actif(s) trouvé(s) pour {code_oaci}")
                with st.container(height=680):
                    for num, texte in liste_notams:
                        st.markdown(f"**📌 {num}**")
                        st.info(texte)
            else:
                st.success(f"✅ Aucun NOTAM actif signalé pour `{code_oaci}`.")
        else:
            st.info(f"`{code_oaci}` est une base ULM sans code OACI à 4 lettres : sélectionnez l'aérodrome OACI voisin pour voir ses NOTAM.")
        url_sofia = "https://sofia-briefing." + "aviation-civile.gouv.fr/sofia/pages/notamsearchaero.html"
        st.link_button(f"🇫🇷 NOTAM nationaux SIA France ({code_oaci})", url_sofia, use_container_width=True)

afficher_vac_et_notam(oaci, nom)










# === MODULE_NAVIGATION_ROUTE_TEMSI ===
st.divider()
with st.expander("🧭 Préparation de Route, Carte TEMSI & Tracé", expanded=True):
    st.caption("Outil d'aide à la visualisation — Ne remplace pas un dossier de vol officiel (Sofia Briefing / SIA).")

    _dict_nav = {}
    # 1. Appel direct à votre fonction charger_terrains() qui extrait déjà tous les codes ULM (local_code / gps_code / ident)
    try:
        _res_t = charger_terrains()
        _base_app = _res_t[0] if isinstance(_res_t, tuple) else _res_t
        if isinstance(_base_app, dict):
            for _code, _info in _base_app.items():
                if isinstance(_info, (tuple, list)) and len(_info) >= 3:
                    _dict_nav[str(_code).strip().upper()] = {
                        "name": str(_info[2]).strip(),
                        "lat": float(_info[0]),
                        "lon": float(_info[1])
                    }
    except Exception:
        pass

    # 2. Sécurité supplémentaire sur fr_airports.csv (ident, local_code et gps_code)
    _csv_fr = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fr_airports.csv")
    if os.path.exists(_csv_fr):
        try:
            _df_a = pd.read_csv(_csv_fr, on_bad_lines="skip")
            _df_fr = _df_a[(_df_a["iso_country"] == "FR") & (_df_a["type"] != "closed")].copy()
            for _, _r in _df_fr.dropna(subset=["latitude_deg", "longitude_deg"]).iterrows():
                _nom = str(_r.get("name", "")).strip()
                _la, _lo = float(_r["latitude_deg"]), float(_r["longitude_deg"])
                for _col in ("ident", "local_code", "gps_code"):
                    if _col in _r and pd.notna(_r[_col]):
                        _c = str(_r[_col]).strip().upper()
                        if _c and _c not in _dict_nav:
                            _dict_nav[_c] = {"name": _nom, "lat": _la, "lon": _lo}
        except Exception:
            pass

    st.caption(f"Base active : **{len(_dict_nav)} terrains français** (Aérodromes OACI + Bases ULM BASULM)")
    c_dep, c_arr, c_vit = st.columns(3)
    with c_dep:
        dep_nav = st.text_input("Départ (OACI / ULM)", value="LFRC", key="nav_dep_rest").upper().strip()
    with c_arr:
        arr_nav = st.text_input("Arriv?e (OACI / ULM)", value=oaci, key=f"nav_arr_{oaci}").upper().strip()
    with c_vit:
        vp_kt = st.number_input("Vp croisière (kt)", min_value=45, max_value=200, value=70, step=5, key="nav_vp_rest")

    if dep_nav in _dict_nav and arr_nav in _dict_nav:
        p1, p2 = _dict_nav[dep_nav], _dict_nav[arr_nav]
        phi1, phi2 = math.radians(p1["lat"]), math.radians(p2["lat"])
        dphi, dlam = math.radians(p2["lat"] - p1["lat"]), math.radians(p2["lon"] - p1["lon"])
        a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlam/2)**2
        dist_nm = round(2 * 3440.065 * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)
        rv = round((math.degrees(math.atan2(math.sin(dlam)*math.cos(phi2), math.cos(phi1)*math.sin(phi2) - math.sin(phi1)*math.cos(phi2)*math.cos(dlam))) + 360) % 360)
        dec = 1.5
        rm = round((rv - dec + 360) % 360)
        temps_min = round((dist_nm / vp_kt) * 60)

        # Vent de l'aerodrome de depart de la route (METAR si dispo, sinon AROME)
        _st_nav, _ = station_proche(dep_nav, p1["lat"], p1["lon"])
        _m_nav, _ = get_metar_taf(_st_nav)
        _dir_nav, _vit_nav, _src_nav = dir_s, vit_s, src_v
        if _m_nav:
            _, _, _, _sp_n, _, _dv_n, _ = decoder_bulletin(_m_nav)
            if _dv_n is not None:
                _dir_nav, _vit_nav, _src_nav = _dv_n, float(_sp_n), f"METAR {_st_nav}"
        else:
            try:
                _df_n = get_arome(p1["lat"], p1["lon"])
                _rn = _df_n[_df_n["Heure"] >= maintenant].head(1).squeeze()
                _dir_nav, _vit_nav, _src_nav = int(_rn["Dir (°)"]), float(_rn["Vent (kt)"]), f"AROME {dep_nav}"
            except Exception:
                pass

        # Convention aero : Vent de droite -> Derive Gauche (-) -> Correction droite (+) -> Cm = Rm - X
        ang_v = math.radians(_dir_nav - rm)
        vt_nav = _vit_nav * math.sin(ang_v)  # > 0 si vent vient de droite
        vf_nav = _vit_nav * math.cos(ang_v)  # > 0 si vent de face
        corr_deg = round(math.degrees(math.asin(max(-0.95, min(0.95, vt_nav / vp_kt)))))
        derive_x = -corr_deg
        cap_mag = round((rm - derive_x + 360) % 360)
        vs_kt = max(15.0, round(vp_kt * math.cos(math.radians(derive_x)) - vf_nav, 1))
        temps_vent = round((dist_nm / vs_kt) * 60)
        cote_x = "Gauche" if derive_x < 0 else ("Droite" if derive_x > 0 else "Nulle")

        st.success(f"**Trajet :** {p1['name']} ({dep_nav}) -> {p2['name']} ({arr_nav}) | **Vent ({_src_nav}) :** {int(_dir_nav):03d}° / {int(round(_vit_nav))} kt")
        m1, m2, m3 = st.columns(3)
        m1.metric("Distance", f"{dist_nm} NM")
        m2.metric("Route Magnétique (Rm)", f"{rm:03d}°")
        m3.metric("Temps sans vent", f"{temps_min // 60}h {temps_min % 60:02d}min")
        m4, m5, m6 = st.columns(3)
        m4.metric("Dérive (X)", f"{derive_x:+d}° ({cote_x})")
        m5.metric("Cap Magnétique (Cm)", f"{cap_mag:03d}°")
        m6.metric(f"Temps avec vent (Vs {int(round(vs_kt))} kt)", f"{temps_vent // 60}h {temps_vent % 60:02d}min")

        # 1. Carte Synoptique Temps Réel générée en direct (Pression QNH, Nuages & Vents sur la France)
        st.subheader("🗺️ Carte Synoptique Temps Réel (Pression QNH, Nuages & Vents)")
        try:
            # Grille de points sur la France et la Manche pour tracer les zones nuageuses et la pression
            _lats_g = [43.0, 45.0, 47.0, 49.0, 51.0]
            _lons_g = [-4.5, -1.5, 1.5, 4.5, 7.5]
            _grid_pts = [(la, lo) for la in _lats_g for lo in _lons_g]
            _lat_str = ",".join(str(p) for p in _grid_pts)
            _lon_str = ",".join(str(p) for p in _grid_pts)

            _r_syn = requests.get(
                "https://api.open-meteo." + "com/v1/forecast",
                params={
                    "latitude": _lat_str,
                    "longitude": _lon_str,
                    "current": "pressure_msl,cloud_cover,wind_speed_10m,wind_direction_10m",
                    "wind_speed_unit": "kn"
                },
                timeout=6,
                verify=False
            ).json()

            if isinstance(_r_syn, list) and len(_r_syn) == len(_grid_pts):
                _z_p = []
                _z_c = []
                _txt_g = []
                for idx_g, item in enumerate(_r_syn):
                    c_g = item.get("current", {})
                    p_val = round(c_g.get("pressure_msl", 1013))
                    cl_val = c_g.get("cloud_cover", 0)
                    ws_val = round(c_g.get("wind_speed_10m", 0))
                    wd_val = round(c_g.get("wind_direction_10m", 0))
                    _z_p.append(p_val)
                    _z_c.append(cl_val)
                    _txt_g.append(f"{p_val} hPa<br>Nuages {cl_val}%<br>{wd_val:03d}°/{ws_val}kt")

                import plotly.graph_objects as _go_syn
                _fig_syn = _go_syn.Figure()
                # Fond nuageux et pression sur la France
                _fig_syn.add_trace(_go_syn.Scattermap(
                    lat=[p for p in _grid_pts],
                    lon=[p for p in _grid_pts],
                    mode="markers+text",
                    marker=dict(
                        size=38,
                        color=_z_c,
                        colorscale=[[0, "rgba(135, 206, 250, 0.25)"], [0.5, "rgba(160, 174, 192, 0.55)"], [1, "rgba(45, 55, 72, 0.80)"]],
                        showscale=True,
                        colorbar=dict(title="Nuages %", len=0.7)
                    ),
                    text=[f"{p} hPa" for p in _z_p],
                    hovertext=_txt_g,
                    textfont=dict(size=10, color="#1A202C")
                ))
                # Superposer le trait de votre route directement sur cette carte synoptique
                _fig_syn.add_trace(_go_syn.Scattermap(
                    lat=[p1["lat"], p2["lat"]],
                    lon=[p1["lon"], p2["lon"]],
                    mode="lines+markers+text",
                    text=[dep_nav, arr_nav],
                    textposition="top center",
                    line=dict(width=4, color="#E63946"),
                    marker=dict(size=11, color="#E63946"),
                    name="Route"
                ))
                _fig_syn.update_layout(
                    map_style="open-street-map",
                    map=dict(center=dict(lat=47.5, lon=1.5), zoom=4.6),
                    margin={"r": 0, "t": 0, "l": 0, "b": 0},
                    height=460,
                    showlegend=False
                )
                st.plotly_chart(_fig_syn, width='stretch')
        except Exception:
            st.info("Carte synoptique temporairement indisponible.")

        st.link_button("🇫🇷 Ouvrir la TEMSI France basse couche officielle (Météo-France Aéroweb)", "https://aviation.meteo." + "fr/", width='stretch')
        # 2. Carte OACI IGN France officielle (Géoplateforme IGN) avec trait plein rouge
        st.subheader("🗺️ Tracé de la route")
        lats = [p1["lat"], p2["lat"]]
        lons = [p1["lon"], p2["lon"]]
        etapes = [f"{dep_nav}", f"{arr_nav}"]

        import plotly.graph_objects as _go_nav
        _fig_nav = _go_nav.Figure(_go_nav.Scattermap(
            mode="lines+markers+text",
            lon=lons,
            lat=lats,
            text=etapes,
            textposition="top center",
            textfont=dict(size=12, color="#1D3557", family="Arial Black"),
            line=dict(width=4, color="#E63946"),
            marker=dict(size=11, color="#E63946")
        ))
        _fig_nav.update_layout(
            map_style="open-street-map",
            map=dict(
                center=dict(lat=sum(lats)/len(lats), lon=sum(lons)/len(lons)),
                zoom=7.0
            ),
            margin={"r": 0, "t": 0, "l": 0, "b": 0},
            height=480
        )
        st.plotly_chart(_fig_nav, width='stretch')

        st.link_button("🗺️ Ouvrir la vraie Carte OACI-VFR IGN (Géoportail officiel)", "https://www.geoportail." + "gouv.fr/donnees/carte-oaci-vfr", width='stretch')
        # 3. Vérification réglementaire (URLs découpées pour éviter tout troncage)
        st.subheader("⚠️ Vérification réglementaire (NOTAM, SUP AIP, AZBA, ZRT)")
        b1, b2, b3 = st.columns(3)
        b1.link_button("🛫 Sofia Briefing (NOTAM & PIB)", "https://sofia-briefing." + "aviation-civile.gouv.fr/", width='stretch')
        b2.link_button("🪖 Carte AZBA / RTBA (SIA)", "https://www.sia." + "aviation-civile.gouv.fr/schedules", width='stretch')
        b3.link_button("📄 SUP AIP en vigueur (SIA)", "https://www.sia." + "aviation-civile.gouv.fr/documents/htmlshow?f=dvd/eAIP/SUP_AIP/FR/index-fr-FR.html", width='stretch')
    else:
        st.warning(f"Saisissez deux codes valides parmi les {len(_dict_nav)} terrains disponibles (ex: LFRC, LFRN, LFOM, LFAU...).")


def _generer_html_dossier_vol():
    import html as _h
    from datetime import datetime as _dt, timezone as _tz
    now_loc = _dt.now().strftime("%d/%m/%Y %H:%M")
    now_utc = _dt.now(_tz.utc).strftime("%d/%m/%Y %H:%M UTC")
    pistes_str = ", ".join([f"{lp} ({q1:03d}°/{q2:03d}°)" for lp, q1, q2 in pistes]) if pistes else "Non renseignées"

    # Infos METAR détaillées + Code couleur Visi/Plafond + Altitude-Densité & Givrage Carburateur
    bloc_metar_metrics = ""
    if metar:
        _v_t, _p_t, _c_t, _, _, _, _ = decoder_bulletin(metar)
        _t_t, _q_t, _vis_t = extraire_temp_qnh(metar)
        (_cv, _bgv, _bdv, _icv), (_cp, _bgp, _bdp, _icp) = _badge_vfr_vis_plaf(_vis_t, _p_t)
        (_da_t, _da_s, _da_c, _da_bg, _da_bd, _da_ic), (_gv_t, _gv_s, _gv_c, _gv_bg, _gv_bd, _gv_ic) = _calc_da_et_givrage(lat, lon, _t_t, _q_t)
        bloc_metar_metrics = f"""
        <div class="grid6">
            <div><span>Vent</span><b>{_h.escape(str(_v_t))}</b></div>
            <div style="background:{_bgv};border-color:{_bdv};"><span style="color:#334155;">Visibilité</span><b style="color:{_cv};">{_icv} {_h.escape(str(_vis_t))}</b></div>
            <div style="background:{_bgp};border-color:{_bdp};"><span style="color:#334155;">Plafond</span><b style="color:{_cp};">{_icp} {_h.escape(str(_p_t))}</b></div>
            <div><span>Nuages</span><b>{_h.escape(str(_c_t))}</b></div>
            <div><span>Temp/Td</span><b>{_h.escape(str(_t_t))}</b></div>
            <div><span>QNH</span><b>{_h.escape(str(_q_t))}</b></div>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-bottom:6px;">
            <div style="background:{_da_bg};border:1px solid {_da_bd};border-radius:4px;padding:4px 8px;">
                <span style="display:block;font-size:8.5px;color:#334155;text-transform:uppercase;">⛰️ Altitude-Densité (Performances)</span>
                <b style="font-size:11.5px;color:{_da_c};">{_da_ic} {_h.escape(str(_da_t))}</b>
                <span style="display:block;font-size:9px;color:#334155;">{_h.escape(str(_da_s))}</span>
            </div>
            <div style="background:{_gv_bg};border:1px solid {_gv_bd};border-radius:4px;padding:4px 8px;">
                <span style="display:block;font-size:8.5px;color:#334155;text-transform:uppercase;">❄️ Risque de Givrage Carburateur</span>
                <b style="font-size:11.5px;color:{_gv_c};">{_gv_ic} {_h.escape(str(_gv_t))}</b>
                <span style="display:block;font-size:9px;color:#334155;">{_h.escape(str(_gv_s))}</span>
            </div>
        </div>"""

    metar_html = f"<div class='mono'><b>METAR ({_h.escape(str(st_ref))}) :</b> {_h.escape(str(metar))}</div>" if metar else f"<div class='muted'>Aucun METAR disponible pour {_h.escape(str(st_ref))}.</div>"
    taf_html = f"<div class='mono'><b>TAF ({_h.escape(str(st_ref))}) :</b> {_h.escape(str(taf))}</div>" if taf else ""

    # Tableau AROME (12 prochaines échéances avec Verdict VFR sans vent)
    arome_rows = ""
    if df_ar is not None and not df_ar.empty:
        sub_p = df_ar[df_ar["Heure"] >= maintenant].head(12)
        if sub_p.empty:
            sub_p = df_ar.head(12)
        for _, rw in sub_p.iterrows():
            hh = rw["Heure"].strftime("%d/%m %H:%M") if hasattr(rw["Heure"], "strftime") else str(rw["Heure"])
            dd = f"{int(rw['Dir (°)']):03d}°" if pd.notna(rw.get("Dir (°)")) else "-"
            vv = f"{rw['Vent (kt)']:.0f} kt" if pd.notna(rw.get("Vent (kt)")) else "-"
            rr = f"{rw['Rafales (kt)']:.0f} kt" if pd.notna(rw.get("Rafales (kt)")) else "-"
            tr = f"{rw['Travers QFU (kt)']:.1f} kt" if pd.notna(rw.get("Travers QFU (kt)")) else "-"
            _pl_v = rw.get("Plafond est. (ft)")
            _vk_v = float(rw["Visibilité (km)"]) if pd.notna(rw.get("Visibilité (km)")) else 10.0
            _pr_v = float(rw["Pluie (mm)"]) if pd.notna(rw.get("Pluie (mm)")) else 0.0
            _red_p = (pd.notna(_pl_v) and _pl_v < 1500) or (_vk_v < 5.0) or (_pr_v >= 1.5)
            _org_p = (pd.notna(_pl_v) and _pl_v < 3000) or (_vk_v < 8.0) or (_pr_v > 0.1)
            if _red_p:
                _rbg, _rcol, _rvrd = "#fee2e2", "#991b1b", "🔴 NO-GO"
            elif _org_p:
                _rbg, _rcol, _rvrd = "#ffedd5", "#9a3412", "🟠 VIGIL."
            else:
                _rbg, _rcol, _rvrd = "#dcfce7", "#166534", "🟢 VFR"
            pl = f"{int(_pl_v)} ft" if pd.notna(_pl_v) else "CAVOK"
            vk_s = ">10 km" if _vk_v >= 10 else f"{_vk_v:.1f} km"
            pr_s = f"{_pr_v:.1f} mm" if _pr_v >= 0.2 else "-"
            arome_rows += (
                f"<tr><td>{hh}</td>"
                f"<td style='background:{_rbg};color:{_rcol};font-weight:bold;'>{_rvrd}</td>"
                f"<td>{dd}</td><td>{vv}</td><td>{rr}</td><td><b>{tr}</b></td>"
                f"<td>{pl}</td><td>{vk_s}</td><td>{pr_s}</td></tr>"
            )

    table_arome = f"""
    <table>
        <thead><tr><th>Heure (loc.)</th><th>Verdict VFR</th><th>Dir</th><th>Vent</th><th>Rafales</th><th>Travers QFU {qfu:03d}°</th><th>Plafond</th><th>Visi</th><th>Pluie</th></tr></thead>
        <tbody>{arome_rows}</tbody>
    </table>""" if arome_rows else "<div class='muted'>Données AROME indisponibles.</div>"

    # NOTAM officiels
    if len(oaci) == 4 and oaci.isalpha():
        notams_p = recuperer_notams_direct(oaci, 20)
        if notams_p:
            notam_html = "".join([f"<div class='notam-item'><b>📌 {_h.escape(str(n))}</b> — {_h.escape(str(c))}</div>" for n, c in notams_p])
        else:
            notam_html = f"<div class='ok-box'>✅ Aucun NOTAM actif signalé pour {_h.escape(oaci)}.</div>"
    else:
        notam_html = f"<div class='muted'>Base ULM ({_h.escape(oaci)}) : consulter les espaces aériens et la fiche BASULM.</div>"

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<title>Dossier de Vol — {_h.escape(oaci)} ({_h.escape(nom)})</title>
<style>
  @page {{ size: A4 portrait; margin: 10mm; }}
  * {{ -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
  body {{ font-family: Arial, Helvetica, sans-serif; color: #111; font-size: 11px; margin: 0; padding: 12px; }}
  .header {{ display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #1e3a8a; padding-bottom: 6px; margin-bottom: 8px; }}
  .title {{ font-size: 17px; font-weight: bold; color: #1e3a8a; }}
  .sub {{ font-size: 11px; color: #334155; margin-top: 2px; }}
  .meta {{ text-align: right; font-size: 10px; color: #334155; }}
  h2 {{ font-size: 12px; text-transform: uppercase; background: #e2e8f0; color: #0f172a; padding: 4px 8px; margin: 8px 0 5px 0; border-left: 4px solid #1e3a8a; }}
  .box {{ border: 1px solid #cbd5e1; border-radius: 4px; padding: 6px 8px; margin-bottom: 6px; }}
  .grid3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-bottom: 6px; }}
  .grid6 {{ display: grid; grid-template-columns: repeat(6, 1fr); gap: 4px; margin-bottom: 6px; }}
  .grid3 > div, .grid6 > div {{ border: 1px solid #cbd5e1; border-radius: 4px; padding: 4px 6px; text-align: center; background: #f8fafc; }}
  .grid3 span, .grid6 span {{ display: block; font-size: 9px; color: #475569; text-transform: uppercase; }}
  .grid3 b, .grid6 b {{ font-size: 12px; color: #0f172a; }}
  .mono {{ font-family: Consolas, monospace; font-size: 10.5px; background: #f8fafc; border: 1px solid #cbd5e1; padding: 5px 7px; border-radius: 4px; margin-bottom: 4px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 10px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 3px 5px; text-align: center; }}
  th {{ background: #f1f5f9; font-weight: bold; }}
  .notam-item {{ border: 1px solid #cbd5e1; border-left: 3px solid #d97706; padding: 4px 7px; margin-bottom: 4px; border-radius: 3px; background: #fffbeb; }}
  .ok-box {{ border: 1px solid #86efac; background: #f0fdf4; padding: 5px 8px; border-radius: 4px; color: #166534; font-weight: bold; }}
  .muted {{ color: #64748b; font-style: italic; }}
  .notes {{ height: 52px; border: 1px dashed #94a3b8; border-radius: 4px; padding: 4px 6px; color: #64748b; font-size: 9.5px; }}
  .no-print {{ background: #1e3a8a; color: white; border: none; padding: 8px 14px; border-radius: 4px; font-size: 12px; cursor: pointer; margin-bottom: 10px; }}
  @media print {{ .no-print {{ display: none; }} body {{ padding: 0; }} }}
</style>
</head>
<body onload="window.print()">
  <button class="no-print" onclick="window.print()">🖨️ Imprimer / Enregistrer en PDF</button>
  <div class="header">
    <div>
      <div class="title">🛩️ DOSSIER DE VOL — {_h.escape(oaci)} ({_h.escape(nom)})</div>
      <div class="sub">Coordonnées : {lat:.4f}° N, {lon:.4f}° E &nbsp;|&nbsp; Pistes : {_h.escape(pistes_str)} &nbsp;|&nbsp; <b>QFU retenu : {qfu:03d}°</b></div>
    </div>
    <div class="meta">
      Édité le {now_loc} (loc.)<br>
      <b>{now_utc}</b><br>
      Station réf. : {_h.escape(str(st_ref))} ({dist} km)
    </div>
  </div>

  <div class="box"><b>🌙 Nuit Aéronautique :</b> {_h.escape(str(_l1))} &nbsp;—&nbsp; {_h.escape(str(_l2))}</div>

  <h2>🧭 Vent de Travers & Observations ({_h.escape(str(src_v))})</h2>
  <div class="grid3">
    <div><span>Composante de face</span><b>{vf} kt</b></div>
    <div><span>Travers Piste QFU {qfu:03d}°</span><b>{vt} kt ({_h.escape(str(cote))})</b></div>
    <div><span>Travers Rafales</span><b>{vt_raf} kt ({_h.escape(str(cote))})</b></div>
  </div>
  {bloc_metar_metrics}
  {metar_html}
  {taf_html}

  <h2>📈 Prévisions Météo-France AROME (1,3 km)</h2>
  {table_arome}

  <h2>📢 NOTAM en vigueur (SIA / SOFIA-Briefing)</h2>
  {notam_html}

  <h2>✍️ Notes de vol / Fréquences / Carburant</h2>
  <div class="notes">Fréquences (A/A, SIV, FIS) • Altitude circuit • Autonomie / Carburant • Déroutement :</div>
</body>
</html>"""


with st.sidebar:
    st.divider()
    st.markdown("### 🖨️ Dossier de Vol")
    if st.button("??? G?n?rer le Dossier de Vol", key="btn_prep_dossier", use_container_width=True):
        st.session_state["dossier_pret_html"] = _generer_html_dossier_vol()
        st.session_state["dossier_pret_oaci"] = oaci
    if st.session_state.get("dossier_pret_html"):
        st.download_button(
            label=f"?? T?l?charger Dossier {st.session_state.get('dossier_pret_oaci', oaci)} (HTML/PDF)",
            data=st.session_state["dossier_pret_html"],
            file_name=f"Dossier_Vol_{st.session_state.get('dossier_pret_oaci', oaci)}.html",
            mime="text/html",
            use_container_width=True
        )
        st.caption("Ouvrez le fichier t?l?charg? puis faites Ctrl+P -> Enregistrer en PDF.")

    st.divider()
    with st.expander("🪪 Mes Espaces Pilote ULM", expanded=False):
        st.link_button("🪂 Espace Licencié FFPLUM", "https://licencie." + "ffplum.fr/", width='stretch')
        st.link_button("🛩️ Mon Espace ULM (Machines DGAC)", "https://monespaceulm." + "aviation-civile.gouv.fr/Zeus/PageIdentification", width='stretch')



st.markdown("""<style>
[data-testid="stSidebar"] a, [data-testid="stSidebar"] a:visited, [data-testid="stSidebar"] a:hover, [data-testid="stSidebar"] a:focus {
    color: #1E293B !important;
}
</style>""", unsafe_allow_html=True)

st.markdown('<style>[data-testid="stSidebar"] a, [data-testid="stSidebar"] a *, [data-testid="stSidebar"] a:visited, [data-testid="stSidebar"] a:visited * { color: #1D3557 !important; }</style>', unsafe_allow_html=True)


st.markdown('<style>[data-testid="stSidebar"] button, [data-testid="stSidebar"] button * { color: #1D3557 !important; }</style>', unsafe_allow_html=True)




