# City Sound Visualizer

A QGIS plugin for interactive visualization of urban soundscapes using OpenStreetMap data. It fetches Points of Interest within a user-defined area, classifies each by its dominant sound source, and renders the results as color-coded map layers whose intensity shifts with the time of day and day of the week.

---

## Overview

Traditional noise maps focus on decibel levels from a single source, usually road traffic. City Sound Visualizer takes a different approach: it maps the **character** of urban sound — distinguishing between birdsong in a park, children in a schoolyard, music spilling from a bar, and mechanical hum from a construction site — and shows how these layers fade in and out across a 24-hour cycle.

The plugin works in three steps:

1. **Fetch** — Query OpenStreetMap for all relevant POIs within a radius of a chosen location.
2. **Classify** — Match each POI to one of 12 sound source categories using a built-in lookup table of 100+ OSM tag combinations.
3. **Visualize** — Render features on the QGIS map canvas with category-specific colors, where the opacity of each color reflects how active that sound source is at the selected hour.

---

## Features

- **OSM-powered**: All spatial data is fetched live from OpenStreetMap via the Overpass API. No local datasets required.
- **12 sound source categories**: From mechanical transportation noise to birdsong and water features, each with a distinct color.
- **24-hour temporal profiles**: Each sound source has an hourly activity curve for both weekdays and weekends, controlling visual intensity.
- **Hourly slider**: Drag to any hour of the day and watch the soundscape shift — schools light up at 8 AM and fade by 6 PM, nightclubs appear after 9 PM.
- **Weekday / Weekend toggle**: Switch between weekday and weekend activity patterns instantly.
- **24-hour animation**: Press Play to watch the full daily cycle animate automatically at adjustable speed.
- **Location search**: Type a place name (geocoded via Nominatim) or enter coordinates directly.
- **Adjustable radius**: Visualize areas from 100 m to 10 km around the center point.
- **Chunked fetching**: Data is retrieved in small batches (one per OSM tag key) to avoid timeouts, with a progress bar and cancel button.
- **Multiple fallback endpoints**: If one Overpass server is busy or rate-limiting, the plugin automatically tries alternatives.

---

## Sound Source Classification

The plugin maps 100+ OSM tag combinations to 12 sound source categories. Each category has a fixed color used throughout the visualization.

| Color | Hex Code | Sound Source | Example POIs |
|-------|----------|--------------|-------------|
| ![#D34604](https://placehold.co/15x15/D34604/D34604.png) | `#D34604` | Human — music | Bars, pubs, cafés, restaurants, nightclubs, music venues, stages |
| ![##fb023d](https://placehold.co/15x15/FB023D/FB023D.png) | `#fb023d` | Human — children | Schools, kindergartens |
| ![#F7CEB3](https://placehold.co/15x15/F7CEB3/F7CEB3.png) | `#F7CEB3` | Human | Residential, offices, libraries, colleges, museums, pedestrian paths |
| ![#FF9B21](https://placehold.co/15x15/FF9B21/FF9B21.png) | `#FF9B21` | Human — sport | Stadiums, sports halls, sports centres, ice rinks |
| ![#EA7dE6](https://placehold.co/15x15/ea7de6/eaA7de6.png) | `#EA7dE6` | Human — mechanical | Residential roads, service roads, cycleways, train stations, bus stops |
| ![#4d20c3](https://placehold.co/15x15/4d20c3/4d20c3.png) | `#4d20c3` | Mechanical — construction | Construction sites, industrial buildings |
| ![#605ece](https://placehold.co/15x15/605ece/605ece.png) | `#605ece` | Mechanical — transportation | Motorways, primary/secondary roads, bus stations, parking, ports |
| ![#4182e6](https://placehold.co/15x15/4182e6/4182e6.png) | `#4182e6` | Mechanical — alarm | Fire stations, police stations, ambulance stations |
| ![#338C20](https://placehold.co/15x15/338C20/338C20.png) | `#338C20` | Nature — greenery | Parks, gardens, grassland, cemeteries, green fields |
| ![#46D4C4](https://placehold.co/15x15/46D4C4/46D4C4.png) | `#46D4C4` | Nature — water | Rivers, canals, ponds, fountains |
| ![#C7F874](https://placehold.co/15x15/C7F874/C7F874.png) | `#C7F874` | Nature — human | Playgrounds, picnic areas |
| ![#5EC57D](https://placehold.co/15x15/5EC57D/5EC57D.png) | `#5EC57D` | Nature — animal | Dog parks, zoos |

---

## Temporal Profiles

Each sound source category has a 24-hour activity profile — a weight between 0.0 (silent) and 1.0 (peak activity) — for both weekdays and weekends. This weight controls the opacity of the rendered color on the map.

Representative examples:

```
TRAFFIC (weekday)                    SCHOOLS (weekday)
1.0│      ╱╲          ╱╲             1.0│        ┌──────────┐
   │     ╱  ╲        ╱  ╲               │       ╱            ╲
0.5│    ╱    ╲──────╱    ╲           0.5│      ╱              ╲
   │   ╱                  ╲             │     ╱                ╲
0.0│──╱                    ╲──       0.0│────╱                  ╲────
   0  4  7  9  12 15 17 20 24          0  4  7  8  12  16 18  24

NIGHTCLUBS (weekend)                 PARKS / GREENERY
1.0│                       ┌──       1.0│
   │                      ╱            │     ╱╲            ╱╲
0.5│                     ╱           0.5│    ╱  ╲──────────╱  ╲
   │                    ╱               │   ╱                  ╲
0.0│────────────────────╱            0.0│──╱                    ╲──
   0  4  8  12  16  20 21 24           0  4  6  9  12 15 18 20 24
```

The profiles capture patterns such as:

- **Morning and evening rush hours** for transportation sources (peaks at 7–9 AM and 5–6 PM on weekdays).
- **School hours only** for children's sound (8 AM–6 PM weekdays, silent on weekends).
- **Late-night peaks** for entertainment and music venues (bars peak around 10–11 PM).
- **Dawn and dusk choruses** for greenery/nature sounds (birds more active at 5–7 AM and 5–7 PM).
- **Near-constant** presence for water features (rivers and fountains vary little).
- **Working hours only** for construction (7 AM–5 PM weekdays, reduced on weekends).

---

## Installation

### From ZIP (recommended)

1. Download `City_Sound_Visualizer.zip`.
2. In QGIS, go to **Plugins → Manage and Install Plugins → Install from ZIP**.
3. Select the ZIP file and click **Install Plugin**.
4. The plugin appears in the toolbar and under **Plugins → City Sound Visualizer**.

### Manual installation

1. Extract `City_Sound_Visualizer.zip`.
2. Copy the `City_Sound_Visualizer` folder to your QGIS plugins directory:
   - **Windows**: `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\`
   - **Linux**: `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/`
   - **macOS**: `~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/`
3. Restart QGIS.
4. Go to **Plugins → Manage and Install Plugins → Installed** and enable "City Sound Visualizer".

### Requirements

- QGIS 3.22 or higher.
- Active internet connection (for Overpass API and Nominatim geocoding).
- No additional Python packages required — the plugin uses only the standard library and PyQt5/QGIS bindings.

---

## Usage

### Step 1: Choose a location

Open the plugin from the toolbar or **Plugins → City Sound Visualizer**.

Either type a place name (e.g. "Mile End, Montreal") and click **Search**, or enter latitude and longitude manually. Set the radius in meters — start with 500 m for a quick test.

### Step 2: Fetch OSM data

Click **"1. Fetch OSM Data"**. The plugin sends chunked queries to the Overpass API, one per OSM tag key. A progress bar shows `[3/15]: highway — 247 features so far`. You can cancel at any time.

Once complete, the status bar reports the total number of classified features found.

### Step 3: Visualize

Click **"2. Visualize Soundscape"**. The map renders three layer groups under "City Sound Visualizer":

- **City Sound — Polygons** (buildings, parks, landuse areas)
- **City Sound — Lines** (roads, paths, waterways)
- **City Sound — Points** (benches, bus stops, fountains mapped as nodes)

The map zooms to fit the fetched extent.

### Step 4: Explore temporal dynamics

- **Hour slider** (0–23): Drag to any hour. The color intensity of every feature updates instantly — schools brighten at 8 AM, bars glow at 10 PM, construction vanishes at night.
- **Weekday / Weekend**: Toggle to see how the soundscape differs. Schools go silent on weekends; parks stay active.
- **Play 24h**: Animates through all 24 hours. Choose speed from Slow (2 s/hr) to Very Fast (0.2 s/hr).

### Step 5: Clean up

Click **"Clear Layers"** to remove all soundscape layers from the project.

---

## Plugin Architecture

```
City_Sound_Visualizer/
├── __init__.py                  # QGIS plugin entry point (classFactory)
├── city_sound_visualizer.py     # Toolbar/menu integration
├── soundscape_dialog.py         # PyQt5 dialog with all UI controls
├── sound_classification.py      # POI lookup table + 24-hour temporal profiles
├── osm_fetcher.py               # Overpass API queries + GeoJSON parsing
├── renderer.py                  # QGIS memory layer creation + categorized styling
├── metadata.txt                 # QGIS plugin metadata
└── icons/
    └── icon.svg                 # Toolbar icon
```

### Data flow

```
User input (location, radius)
        │
        ▼
  osm_fetcher.py ──── Overpass API ──── OpenStreetMap
        │
        ▼
  sound_classification.py
  (match tags → sound source + color)
        │
        ▼
  renderer.py
  (create memory layers, apply categorized
   symbology with time-weighted opacity)
        │
        ▼
  QGIS map canvas
        ▲
        │
  soundscape_dialog.py
  (hour slider / weekday toggle → update opacity)
```

---

## Customization

### Adding new POIs

Edit `sound_classification.py`. Add a new tuple to the `POI_CLASSIFICATION` list:

```python
("amenity", "theatre", "culture", "Human- music", "#D34604"),
```

The format is `(osm_tag, osm_value, category, sound_source, hex_color)`. The plugin will automatically fetch and classify features matching the new entry.

### Modifying temporal profiles

Edit the `TEMPORAL_PROFILES` dictionary in `sound_classification.py`. Each entry is a sound source name mapped to a dict containing `"weekday"` and `"weekend"` keys, each holding a list of 24 floats (index 0 = midnight, index 23 = 11 PM). Values range from 0.0 (no activity) to 1.0 (peak activity).

### Changing colors

Update the hex color (5th element) in the relevant `POI_CLASSIFICATION` entry. The legend and renderer update automatically.

---

## Technical Notes

- **Data storage**: All features are held in QGIS memory layers. Nothing is written to disk. Closing the project discards the data.
- **Coordinate system**: All data uses EPSG:4326 (WGS 84).
- **Bounding box**: The radius is converted to a rectangular bounding box for the Overpass query. Features at the corners may slightly exceed the true circular radius.
- **Temporal styling**: Updating the hour slider rebuilds the categorized renderer with new alpha values. This is fast because no geometry is recomputed — only symbol colors change.
- **Rate limiting**: The Overpass API enforces rate limits. If you get 429 errors, wait 30 seconds and retry, or reduce the radius. The plugin retries automatically with delays.
- **Point features**: Some OSM POIs (benches, bus stops, fountains) are stored as single nodes rather than polygons. These appear as marker symbols on the map.

---

## Limitations and Future Work

- **No sound level modeling**: The plugin visualizes sound source *presence and activity*, not propagated decibel levels. It does not account for distance attenuation, barriers, or reflections.
- **Modeled temporal profiles**: The 24-hour curves are expert estimates, not measured data. They can be replaced with empirical profiles as data becomes available.
- **No sound propagation buffers**: Point features appear as dots rather than influence zones. A future version could buffer points into circles sized by the typical sound reach of each source type.
- **Static profiles**: The temporal profiles are the same everywhere. A future version could incorporate local data (e.g., actual opening hours from OSM tags, traffic count data from municipal APIs).
- **No seasonal variation**: Activity patterns do not change by season. Parks and outdoor venues are more active in summer; this is not yet reflected.

---

## License

MIT License

---

## Acknowledgments

- **OpenStreetMap** contributors for the spatial data.
- **Overpass API** for the query infrastructure.
- **Nominatim** for geocoding.
- **QGIS** for the geospatial platform and plugin framework.
