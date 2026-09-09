#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
update_kolada_data.py
======================
Uppdaterar digitaliseringsindex (index.html) med senare Kolada-data.

VARFÖR BARA DIMENSION C OCH E?
--------------------------------
Ursprungliga index.html innehåller bara redan hopblandade 0-1-poäng per
dimension (A-F). För A (PTS 70% + Kolada 30%) och B (Kolada 50% + Webperf
50%) går det INTE att räkna ut den isolerade Kolada-andelen ur det sparade
talet utan att gissa — det skulle ge falsk precision. Därför:

  - C (Styrning & ledning) och E (Kompetens) är 100% Kolada -> uppdateras
    fullt ut till valt år (--year, default 2025).
  - A, B, D, F fryses vid sitt gamla värde (--prev-year, default 2024)
    tills PTS/Webperf.se/dataportal.se-delarna byggs om separat.

Scriptet är tydligt märkt i UI:t (undertext + footer) vilket år som gäller
för respektive dimension, så det inte ser ut som mer uppdaterat än det är.

ANVÄNDNING
----------
    pip install requests
    python3 update_kolada_data.py                # år 2025 vs 2024
    python3 update_kolada_data.py --year 2026     # nästa år, samma logik

Kräver internetåtkomst till https://api.kolada.se (körs lokalt, INTE i
en sandboxad miljö utan nätverksåtkomst).

VAD SCRIPTET GÖR
-----------------
 1. Läser nuvarande index.html, extraherar inbäddad DATA (föregående år).
 2. Arkiverar nuvarande index.html oförändrad till archive/<prev-year>/index.html
    (skippas om filen redan finns där — scriptet är idempotent).
 3. Hämtar KPI-data för dimension C och E från Kolada API v3 för valt år.
 4. Min-max-normaliserar varje KPI (0-1) över samtliga kommuner, snittar ihop
    till en dimensionspoäng per kommun. NA -> 0.5 (neutral), samma regel som
    footer i originalet alltid har angett.
 5. Skriver ny index.html:
      - DATA        = A,B,D,F oförändrat (prev-year) + C,E uppdaterat (year)
      - DATA_PREV   = hela förra årets DATA, används för delta-vyn i UI
      - Ny knapp i UI: "Visa förändring <prev-year>-><year>" (kolumner ΔC, ΔE)
      - Undertext/footer uppdaterad med vintage per dimension
"""

import argparse
import json
import re
import sys
import shutil
from datetime import date
from pathlib import Path
from statistics import mean

try:
    import requests
except ImportError:
    sys.exit("Saknar paketet 'requests'. Kör: pip install requests")

KOLADA_BASE = "https://api.kolada.se/v3"

# KPI-grupp "Digitalisering i kommuner och regioner - Kommun" (G2KPI178442)
# https://api.kolada.se/v3/kpi_groups/G2KPI178442

# C — Styrning & ledning: digitala styrnings-/automatiseringsindikatorer
# (Ja=1 / Nej=0 i Kolada, dvs redan 0-1-skalade)
KPIS_C = {
    "U07353": "Ledningssystem för systematiskt kvalitetsarbete, välfärdsteknik",
    "U20341": "Automatiserade handläggnings-/adm. processer, äldreomsorg",
    "U26341": "Automatiserade processer, funktionsnedsättning (SoL)",
    "U28341": "Automatiserade processer, funktionsnedsättning (LSS)",
    "U30341": "Automatiserade processer, familjerätt",
    "U31341": "Automatiserade processer, ekonomiskt bistånd",
    "U33341": "Automatiserade processer, barn och unga",
    "U35341": "Automatiserade processer, vuxna missbruk",
}

# E — Kompetens: digital källkritik i undervisningen, andel (%)
KPIS_E = {
    "N15325": "Pedagogisk personal, källkritikundervisning",
    "N15626": "Elever åk 5, källkritik",
    "N15656": "Elever åk 8, källkritik",
    "N17686": "Gymnasieelever år 2, källkritik",
}

MUNI_ID_RE = re.compile(r"^\d{4}$")


def kolada_get_all(path):
    """GET mot Kolada v3 med paginering via next_url. Returnerar lista av 'values'-poster."""
    url = f"{KOLADA_BASE}{path}"
    out = []
    while url:
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        payload = r.json()
        out.extend(payload.get("values", []))
        url = payload.get("next_url")
    return out


def fetch_kpi_year(kpi_id, year):
    """Returnerar dict {muni_id: värde} för en KPI ett givet år (gender=T, status ok)."""
    records = kolada_get_all(f"/data/kpi/{kpi_id}/year/{year}")
    out = {}
    for rec in records:
        muni = rec.get("municipality", "")
        if not MUNI_ID_RE.match(muni):
            continue  # hoppa över gruppkoder (G...)
        for v in rec.get("values", []):
            if v.get("gender") == "T" and v.get("status", "") == "" and v.get("value") is not None:
                out[muni] = float(v["value"])
    return out


def minmax_normalize(values_by_kpi, muni_ids):
    """
    values_by_kpi: {kpi_id: {muni_id: raw_value}}
    Returnerar {kpi_id: {muni_id: normaliserat 0-1 värde}}
    """
    normed = {}
    for kpi_id, vals in values_by_kpi.items():
        present = [vals[m] for m in muni_ids if m in vals]
        if not present:
            normed[kpi_id] = {}
            continue
        lo, hi = min(present), max(present)
        span = hi - lo
        normed[kpi_id] = {}
        for m in muni_ids:
            if m not in vals:
                continue
            normed[kpi_id][m] = 0.5 if span == 0 else (vals[m] - lo) / span
    return normed


def compute_dimension(kpi_ids, year, muni_ids):
    """Hämtar + normaliserar en uppsättning KPI:er och snittar till en dimensionspoäng per kommun."""
    raw = {k: fetch_kpi_year(k, year) for k in kpi_ids}
    coverage = {k: len(v) for k, v in raw.items()}
    normed = minmax_normalize(raw, muni_ids)
    scores = {}
    na_count = 0
    for m in muni_ids:
        vals = [normed[k][m] for k in kpi_ids if m in normed.get(k, {})]
        if vals:
            scores[m] = round(mean(vals), 4)
        else:
            scores[m] = None  # NA -> null, hanteras i UI (uteslut/omvikta)
            na_count += 1
    return scores, coverage, na_count


def extract_data_array(html_text, varname="DATA"):
    m = re.search(rf"const {varname}\s*=\s*(\[.*?\]);", html_text, re.S)
    if not m:
        sys.exit(f"Hittade inte 'const {varname}=[...]' i index.html — avbryter utan att röra filen.")
    return json.loads(m.group(1))


def extract_prev_year(html_text, default):
    # Matchar både originalformatet ("Dimensionsdata 2024") och det nya
    # per-dimension-formatet ("A,B,D,F: 2024 · C,E: 2025") — A/B/D/F-talet
    # är den frusna vintage som nästa körnings "prev" ska utgå från.
    m = re.search(r"A,B,D,F:\s*(\d{4})", html_text) or re.search(r"Dimensionsdata (\d{4})", html_text)
    return int(m.group(1)) if m else default


BASE_TR = (
    'tr.innerHTML=`<td style="text-align:right;color:#999">${m.rank}</td>'
    '<td style="color:${HL_COLORS[m.id]||\'#111\'};font-weight:${isHL?\'500\':\'400\'}">${m.name}</td>'
    '<td style="text-align:right;font-weight:500">${(m.score*100).toFixed(1)}</td>'
    '<td style="text-align:right;color:#666">${fmt(m.A)}</td>'
    '<td style="text-align:right;color:#666">${fmt(m.B)}</td>'
    '<td style="text-align:right;color:#666">${fmt(m.C)}</td>'
    '<td style="text-align:right;color:#666">${fmt(m.D)}</td>'
    '<td style="text-align:right;color:#666">${fmt(m.E)}</td>'
    '<td style="text-align:right;color:#666">${fmt(m.F)}</td>`;'
)


def build_html(old_html, new_data, prev_data, year, prev_year, run_date):
    """
    Bygger ny index.html-text utifrån mall i old_html, med DATA/DATA_PREV + delta-UI.

    IDEMPOTENT: kan köras på en redan uppdaterad (tidigare transformerad) index.html
    utan att duplicera knappar/CSS/kolumner — varje steg stripper sin egen
    tidigare injicerade version innan den läggs till på nytt. Det behövs eftersom
    nästa års körning läser IN FÖRRA årets redan-transformerade fil som mall.
    """
    html = old_html

    # 1) Undertext (helt block, redan idempotent — matchar oavsett innehåll)
    html = re.sub(
        r'<p class="sub">.*?</p>',
        f'<p class="sub">290 svenska kommuner · A,B,D,F: {prev_year} · C,E: {year} (Kolada) · '
        f'Justera vikterna och se ranking i realtid</p>',
        html, count=1, flags=re.S,
    )

    # 1b) Versionsnot — strip ev. gammal (inkl. omgivande tomrader), sätt in färsk
    html = re.sub(r'\n*<p class="version-note">.*?</p>\n*', "\n\n", html, flags=re.S)
    html = html.replace(
        '<div class="disclaimer">',
        f'<p class="version-note">Senast uppdaterad: {run_date} — C och E uppdaterade till '
        f'Kolada {year}-data (A, B, D, F oförändrat sedan {prev_year}).</p>\n\n'
        '<div class="disclaimer">',
        1,
    )

    # 2) Footer (helt block, redan idempotent)
    html = re.sub(
        r"<footer>.*?</footer>",
        f"<footer>Källa: Kolada (C,E: {year}), PTS/dataportal.se/Webperf.se (A,B,D,F: {prev_year}, ej "
        f"uppdaterat) · Beräkning: min-max normalisering, viktad summa · "
        f"NA: uteslut & omvikta (C→p25) · ≥2 saknade → utanför ranking · "
        f"<a href=\"archive/{prev_year}/index.html\">Se {prev_year}-versionen</a></footer>",
        html, count=1, flags=re.S,
    )

    # 3) CSS för delta-kolumner — bara om den inte redan finns
    if ".delta-col{display:none}" not in html:
        html = html.replace(
            "footer{margin-top:24px;font-size:11px;color:#aaa}",
            "footer{margin-top:24px;font-size:11px;color:#aaa}\n"
            "footer a{color:#888}\n"
            ".version-note{font-size:11px;color:#999;margin-bottom:14px}\n"
            ".delta-col{display:none}\n"
            "table.show-delta .delta-col{display:table-cell}\n"
            ".delta-pos{color:#178f6b}\n"
            ".delta-neg{color:#c44569}",
        )

    # 4) Delta-knapp — byt bara etiketten om knappen redan finns (den kan sitta
    # inuti ett <span class="ctl"> med info-ikon; då får den inte flyttas).
    # Saknas den helt (ojusterad grundmall) sätts den in efter CSV-knappen.
    if 'id="delta-btn"' in html:
        html = re.sub(
            r'(<button onclick="toggleDelta\(\)" id="delta-btn">).*?(</button>)',
            lambda m: m.group(1) + f"Visa förändring {prev_year}→{year}" + m.group(2),
            html, count=1, flags=re.S,
        )
    else:
        html = html.replace(
            '<button onclick="exportCSV()">↓ Ladda ner CSV</button>',
            '<button onclick="exportCSV()">↓ Ladda ner CSV</button>\n'
            f'  <button onclick="toggleDelta()" id="delta-btn">Visa förändring {prev_year}→{year}</button>',
            1,
        )

    # 5) Extra kolumner i tabellhuvud + colgroup — bara om de inte redan finns
    if 'class="delta-col"' not in html.split("<tbody", 1)[0]:
        html = html.replace(
            "<colgroup><col><col><col><col><col><col><col><col><col></colgroup>",
            "<colgroup><col><col><col><col><col><col><col><col><col><col class=\"delta-col\">"
            "<col class=\"delta-col\"></colgroup>",
            1,
        )
        html = html.replace(
            '<th style="text-align:right">F</th>\n</tr></thead>',
            '<th style="text-align:right">F</th>\n'
            f'<th class="delta-col" style="text-align:right">ΔC</th>\n'
            f'<th class="delta-col" style="text-align:right">ΔE</th>\n'
            "</tr></thead>",
            1,
        )

    # 6) DATA / DATA_PREV — matchar BÅDE ojusterad (const DATA=[...];) och redan
    # transformerad (...const DATA_PREV=[...];\nlet showDelta=false;) form.
    data_json = json.dumps(new_data, ensure_ascii=False)
    prev_json = json.dumps(prev_data, ensure_ascii=False)
    html = re.sub(
        r"const DATA=\[.*?\];(\nconst DATA_PREV=\[.*?\];\nlet showDelta=false;)?",
        f"const DATA={data_json};\nconst DATA_PREV={prev_json};\nlet showDelta=false;",
        html, count=1, flags=re.S,
    )

    # 7) toggleDelta()+prevOf() — matchar BÅDE frånvaro och tidigare injicerad version
    html = re.sub(
        r"(function toggleDelta\(\)\{.*?\nfunction prevOf\(id\)\{return DATA_PREV\.find\(x=>x\.id===id\);\}\n)?"
        r"function update\(\)\{",
        "function toggleDelta(){\n"
        "  showDelta=!showDelta;\n"
        "  document.querySelector('table').classList.toggle('show-delta',showDelta);\n"
        f"  document.getElementById('delta-btn').textContent=showDelta?'Dölj förändring':'Visa förändring "
        f"{prev_year}→{year}';\n"
        "}\n"
        "function prevOf(id){return DATA_PREV.find(x=>x.id===id);}\n"
        "function update(){",
        html, count=1, flags=re.S,
    )

    # 8) tr.innerHTML — matchar BÅDE bas-mallen och den redan utökade delta-versionen
    delta_tr = (
        "const pv=prevOf(m.id);\n"
        "    const dC=pv?Math.round((m.C-pv.C)*100):null,dE=pv?Math.round((m.E-pv.E)*100):null;\n"
        "    const dFmt=d=>d===null?'–':(d>0?'+':'')+d+(d>0?' <span class=\"delta-pos\">▲</span>'"
        ":d<0?' <span class=\"delta-neg\">▼</span>':'');\n"
        "    " + BASE_TR[:-2] +
        '<td class="delta-col" style="text-align:right">${dFmt(dC)}</td>'
        '<td class="delta-col" style="text-align:right">${dFmt(dE)}</td>`;'
    )
    # Strip ev. tidigare delta-utökning tillbaka till bas-tr, ersätt sen alltid basen
    html = re.sub(
        r"const pv=prevOf\(m\.id\);\n.*?\n {4}" + re.escape(BASE_TR[:-2]) +
        r'<td class="delta-col" style="text-align:right">\$\{dFmt\(dC\)\}</td>'
        r'<td class="delta-col" style="text-align:right">\$\{dFmt\(dE\)\}</td>`;',
        BASE_TR, html, flags=re.S,
    )
    html = html.replace(BASE_TR, delta_tr, 1)

    # 9) Info-text ovanför tabellen (helt block, redan idempotent)
    html = re.sub(
        r'<p class="tbl-info">.*?</p>',
        '<p class="tbl-info">Topp 30 + markerade städer (färgade) · Kolumner A–F = dimensionspoäng ×100 · '
        f'"Visa förändring" visar ΔC/ΔE i poäng sedan {prev_year}</p>',
        html, count=1, flags=re.S,
    )

    return html


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, default=2025, help="Nytt datauttag för dimension C/E (default 2025)")
    ap.add_argument("--prev-year", type=int, default=None,
                     help="Föregående år (läses annars ur nuvarande index.html:s undertext)")
    ap.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parent,
                     help="Sökväg till repo-roten (default: scriptets egen mapp)")
    ap.add_argument("--dry-run", action="store_true", help="Skriv inte filer, visa bara sammanfattning")
    ap.add_argument("--force", action="store_true",
                     help="Kör om även om index.html redan verkar innehålla data för --year (annars avbryts)")
    args = ap.parse_args()

    index_path = args.repo_root / "index.html"
    if not index_path.exists():
        sys.exit(f"Hittar inte {index_path}")

    old_html = index_path.read_text(encoding="utf-8")

    # Skydd mot dubbelkörning: om filen redan har C,E: <year> skulle en ny körning
    # göra DATA_PREV till samma år som DATA (delta blir ~0, jämförelsen förstörs).
    if not args.force and re.search(rf"C,E:\s*{args.year}\b", old_html):
        sys.exit(
            f"index.html verkar redan innehålla C,E-data för {args.year} "
            f"(matchar 'C,E: {args.year}' i undertexten). Avbryter för att inte skriva över "
            f"DATA_PREV med samma år. Kör med --force om du verkligen vill hämta om."
        )

    old_data = extract_data_array(old_html)
    prev_year = args.prev_year or extract_prev_year(old_html, default=args.year - 1)
    muni_ids = [m["id"] for m in old_data]

    print(f"Läste {len(old_data)} kommuner ur nuvarande index.html (vintage {prev_year}).")
    print(f"Hämtar Kolada-data för {args.year} — dimension C ({len(KPIS_C)} KPI:er), "
          f"E ({len(KPIS_E)} KPI:er) ...")

    c_scores, c_cov, c_na = compute_dimension(list(KPIS_C), args.year, muni_ids)
    print(f"  C klar. Täckning per KPI: {c_cov} — {c_na} kommuner utan någon C-KPI (satta till 0.5).")

    e_scores, e_cov, e_na = compute_dimension(list(KPIS_E), args.year, muni_ids)
    print(f"  E klar. Täckning per KPI: {e_cov} — {e_na} kommuner utan någon E-KPI (satta till 0.5).")

    new_data = []
    for m in old_data:
        nm = dict(m)  # kopierar A,B,D,F oförändrat
        # Engångsstädning: 0.5 är NA-sentinelvärdet i den gamla min-max-normaliserade
        # datan för A,B,F (aldrig ett äkta värde där) -> null, så den inte återinförs.
        # D har äkta 0.0-värden (öppna dataset saknas) och rörs INTE.
        for dim in ("A", "B", "F"):
            if nm[dim] == 0.5:
                nm[dim] = None
        nm["C"] = c_scores[m["id"]]
        nm["E"] = e_scores[m["id"]]
        new_data.append(nm)

    # Sammanfattning: största förändringarna (C+E kombinerat)
    diffs = []
    for old, new in zip(old_data, new_data):
        # Guard mot None (NA): hoppa över i denna konsol-sammanfattning bara,
        # påverkar inte sparad data.
        if None in (old["C"], new["C"], old["E"], new["E"]):
            continue
        d = (new["C"] - old["C"]) + (new["E"] - old["E"])
        diffs.append((d, new["name"]))
    diffs.sort(key=lambda x: abs(x[0]), reverse=True)
    print("\nStörsta förändringar (C+E, poäng ×100):")
    for d, name in diffs[:8]:
        print(f"  {name:20s} {d*100:+.1f}")

    if args.dry_run:
        print("\n--dry-run: inga filer skrivna.")
        return

    # Arkivera gammal version
    archive_path = args.repo_root / "archive" / str(prev_year) / "index.html"
    if archive_path.exists():
        print(f"\nArkiv finns redan: {archive_path} (skriver inte över).")
    else:
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(index_path, archive_path)
        print(f"\nArkiverade nuvarande version till {archive_path}")

    run_date = date.today().isoformat()
    new_html = build_html(old_html, new_data, old_data, args.year, prev_year, run_date)
    index_path.write_text(new_html, encoding="utf-8")
    print(f"Skrev ny {index_path} (C,E: {args.year} · A,B,D,F: {prev_year} · "
          f"versionsnot {run_date} · delta-vy tillagd).")
    print("\nGranska diffen (git diff) innan du committar/pushar.")


if __name__ == "__main__":
    main()
