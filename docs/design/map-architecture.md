# Map architecture

Status: implemented on `feat/v2-ui-redesign` (UI redesign). Data contract: D-95 (proposed).
Provider decision: D-97 / ADR 0012.

## Principles (honesty first)

1. **No invented positions.** A site is drawn only where its record has `location` (D-95,
   WGS 84, display only). Sites without one are listed, never placed.
2. **No fake GPS.** Trucks are drawn at their **home site** (`vehicle.site_id`), labelled
   "planned base, not GPS" in the marker's accessible name, the detail card and the map footer.
3. **No fake roads.** Lines are straight connections between located sites (dashed): lanes,
   and the planned trips of the selected truck. They are not road geometry.
4. **Schematic fallback.** With no located site, or no WebGL, the labelled schematic drawing
   (rings, "not to scale") is shown instead.
5. **Same content as text.** A *List* view shows every site and truck with its state.
6. The demo world (`demo_mini_located.v2.json`) has **synthetic** positions in central France
   (straight-line distances match the lane distances). They are labelled synthetic in D-95.

## Layers

```mermaid
flowchart LR
  subgraph features
    OV[Overview] --> W
    NP[Network & fleet] --> W
  end
  subgraph widgets
    W[OperationalMap] --> M[model.ts<br/>records → markers/lines/legend]
    W --> SCH[SchematicMap fallback]
  end
  subgraph ui/map
    W --> L[LazyGeoMap] -.lazy chunk.-> G[GeoMap<br/>only maplibre-gl import]
    G --> B[basemap.ts<br/>style URL + recolour]
    G --> C[MarkerChip]
    W --> LG[MapLegend] & CT[MapControls]
  end
  B -->|HTTPS| OFM[(OpenFreeMap tiles<br/>OpenMapTiles schema)]
```

- `src/ui/map/` — generic, no TRACE logic, no data access (ESLint enforced). `GeoMap.tsx` is
  the only file allowed to import `maplibre-gl`; it is loaded with `React.lazy`, so pages
  without a map never download it (build: `GeoMap-*.js` ≈ 303 kB gzip + worker).
- `src/widgets/operational-map/` — TRACE adapter: `model.ts` (pure, unit tested) turns network
  records + incidents into markers, lines, legend counts and list entities.

## Basemap and provider abstraction

| Setting | Default | How to change |
|---|---|---|
| Style | `https://tiles.openfreemap.org/styles/positron` | `VITE_TRACE_MAP_STYLE_URL` at build time |
| Colours | `--trace-map-land/park/water/road/road-major/label` | `tokens.css` |

At `load`, `paintOverrides()` recolours the OpenMapTiles layers (park → mint, water → cyan,
roads → white, labels subdued). Any MapLibre style using OpenMapTiles layer names gets the same
look; another schema keeps its own colours (the override is best effort, never fatal).

### OpenFreeMap (checked 2026-12-12 on openfreemap.org, ToS updated 2026-11-24)

- Free, "no registration, no user database, no API keys, and no cookies".
- "No limits on the number of map views or requests" (bulk/offline downloads are limited).
- Commercial use: "Yes". Project licence MIT; data from OpenStreetMap, OpenMapTiles schema.
- **Attribution required**; MapLibre shows the style's attribution automatically
  ("OpenFreeMap © OpenMapTiles Data from OpenStreetMap"). We keep the control visible.
- **No SLA**, provided as-is, "may discontinue it at any time without notice".
  Mitigations: the schematic fallback and the "background map could not be loaded" notice keep
  the network usable; for production, self-host OpenFreeMap (documented, MIT) or point
  `VITE_TRACE_MAP_STYLE_URL` at another OpenMapTiles-compatible host. No paid service, no key.
- Requests go from the user's browser to `tiles.openfreemap.org` (Cloudflare CDN). No TRACE data
  is sent; only tile coordinates. If a CSP is added later, allow `connect-src`/`img-src` for the
  tile host and `worker-src blob:`.

## Interaction and accessibility

- Markers are `<button>`s (Tab, Enter/Space), accessible name = full description; selection
  shows a detail card (`role=status`) and highlights the truck's planned trips.
- Legend items are toggle buttons (`aria-pressed`) that filter groups; counts are in text.
- Zoom in/out, fit network, expand (full-screen overlay) controls with labels.
- Cooperative gestures (Ctrl/⌘+scroll, two-finger pan) so the page scroll is not captured.
- Reduced motion: fit and zoom animations are instant.

## Tests

- `ui/map/basemap.test.ts` — recolour mapping.
- `widgets/operational-map/model.test.ts` — only located sites drawn, GPS wording, one line per
  site pair, coordinate validation, marker offsets.
- jsdom has no WebGL, so component tests render the schematic fallback; the WebGL map is checked
  in the browser screenshots (`~/Desktop/TRACE-screenshots/ui-redesign/after/`).
