# Uppdatering till 2025-data — metodik och begränsningar

## Bakgrund

Repot innehöll bara en fristående `index.html` med redan hopblandade
0–1-poäng per dimension (A–F) inbakade som en JS-array. Inget
hämtnings-/beräkningsskript fanns sparat, varken i repot eller lokalt —
den ursprungliga metodiken (exakt vilka KPI:er, exakta vikter inom PTS/
Webperf/dataportal.se-delarna) går alltså inte att återskapa exakt.

## Vad som uppdateras nu

| Dim | Innehåll | Uppdateras? |
|---|---|---|
| A | PTS 70% + Kolada 30% | Nej — går ej att isolera Kolada-andelen ur sparat värde |
| B | Kolada 50% + Webperf 50% | Nej — samma skäl |
| **C** | **Kolada, 100%** | **Ja → 2025** |
| D | dataportal.se | Nej |
| **E** | **Kolada, 100%** | **Ja → 2025** |
| F | Webperf, 100% | Nej |

C och E är de enda dimensionerna som är 100% Kolada-baserade, så de kan
uppdateras utan att gissa på hur den gamla blandningen såg ut.

## KPI-mappning (nydefinierad, dokumenterad i `update_kolada_data.py`)

Källa: Kolada KPI-grupp **G2KPI178442** — "Digitalisering i kommuner och
regioner - Kommun" (https://api.kolada.se/v3/kpi_groups/G2KPI178442).

**C — Styrning & ledning** (digitala styrnings-/automatiseringsindikatorer,
redan 0/1-skalade i Kolada):
U07353, U20341, U26341, U28341, U30341, U31341, U33341, U35341

**E — Kompetens** (digital källkritik i undervisningen, andel %):
N15325, N15626, N15656, N17686

Detta är EN rimlig mappning, inte nödvändigtvis identisk med originalets
(som är förlorad). Vill du ha en annan uppsättning KPI:er, ändra listorna
`KPIS_C` / `KPIS_E` överst i `update_kolada_data.py`.

## Kolada API v3

v2 (`api.kolada.se/v2/...`) är avstängt (410 Gone) sedan hösten 2025. Allt
går nu via v3 (`api.kolada.se/v3/...`, Swagger-docs på
`https://api.kolada.se/v3/docs`).

## Att göra sen (om du vill ha hela indexet på 2025-data)

Kräver att A/B/D/F byggs om från grunden mot respektive källa:

- **A (PTS-delen):** PTS öppna bredbandsdata
- **B (Webperf-delen) och F:** Webperf.se — inget dokumenterat bulk-API för
  alla 290 kommuner; kräver troligen en scan per kommundomän
- **D:** dataportal.se CKAN-API, antal öppna dataset per kommunorganisation

## Körning

```bash
pip install requests
python3 update_kolada_data.py        # bygger ny index.html + arkiverar gamla
git diff --stat                      # granska ändringen
./publish.sh                         # samma sak + commit + push (frågar innan push)
```

Nästa år: `python3 update_kolada_data.py --year 2026`.

## UI-förklaringar (2026-09-09)

`index.html` har fått en utfällbar "Om det här verktyget"-sektion (bakgrund,
syfte, hur sidan läses) samt info-ikoner (`<span class="info" data-tip="…">`)
vid varje reglage, knapp, sektionsrubrik och Poäng-kolumnen.

Två saker i `update_kolada_data.py` ändrades för att regenereringen ska
överleva detta:

- Versionsnoten sätts numera in före `<div class="disclaimer">` istället för
  före `<div class="sliders">` — sliders föregås nu av rubriken
  `<h2 class="sec" id="sec-weights">`.
- Delta-knappen byter bara etikett om den redan finns (den ligger inuti ett
  `<span class="ctl">` med info-ikon och får inte flyttas). Saknas den helt
  sätts den in efter CSV-knappen som förut.

Verifierat: `build_html()` är idempotent på den nya filen (två körningar ger
identisk output).
