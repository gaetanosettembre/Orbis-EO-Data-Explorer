# PRISMA `.he5` structure: verified findings

Findings from running `scripts/inspect_he5.py` on real products (L1, L2C, L2D,
processor versions L1 4.1/4.5, L2C 02.05, L2D 02.06). The PRISMA reader is based on
these observations, not on assumptions. No real data is committed; the synthetic test
fixtures in `backend/tests/` mirror this layout with tiny arrays.

## Filenames

```text
PRS_L1_STD_OFFL_20210107160309_20210107160313_0001.he5
PRS_L2C_STD_20200311190810_20200311190814_0001.he5
PRS_L2D_STD_20210107160309_20210107160313_0001.he5
```

`PRS_<LEVEL>_<PROCESSING>[_<VARIANT>]_<START>_<STOP>_<NNNN>`, times in UTC
(`YYYYMMDDhhmmss`). Derived files sitting next to originals (e.g.
`..._0001_HCO_FULL.tif`, `.he5.aux.xml`) must not be indexed.

## Global (root) attributes

| Attribute | L1 | L2C | L2D | Use |
|---|---|---|---|---|
| `Product_Name` | ✓ | ✓ | ✓ | cross-check with filename |
| `Product_ID` (`PRS_L1_STD`…) | ✓ | ✓ | ✓ | property |
| `Processing_Level` (`1`, `2C`, `2D`) | ✓ | ✓ | ✓ | cross-check with filename level |
| `Product_StartTime` / `Product_StopTime` (ISO, µs, no tz → UTC) | ✓ | ✓ | ✓ | `datetime_start/end` (more precise than filename) |
| `Processor_Name`, `Processor_Version`, `Processing_Time`, `Processing_Station` | ✓ | ✓ | ✓ | properties |
| `Acquisition_Station`, `Image_ID`, `Acquisition_Size` | ✓ | ✓ | ✓ | properties |
| `Sun_azimuth_angle`, `Sun_zenith_angle` | ✓ | ✓ | ✓ | properties |
| `L1_Quality_CCPerc` (cloud %) | ✓ | ✓ | ✓ | `cloud_cover` fallback |
| `Cloudy_pixels_percentage` | – | ✓ | ✓ | `cloud_cover` (preferred) |
| `Sea_pixels_percentage` | – | ✓ | ✓ | property |
| `Product_{UL,UR,LL,LR,center}corner_lat/long` | – | ✓ | ✓ | bbox fallback |
| `Product_*corner_easting/northing`, `Epsg_Code`, `Projection_Name` | – | – | ✓ | properties |

Cloud cover is available as an attribute on every level seen, so no mask statistic is
needed.

## Geolocation

Under `HDFEOS/SWATHS/<swath>/Geolocation Fields/`:

| Level | Swath | Lat / Lon datasets | Shape | dtype | Storage |
|---|---|---|---|---|---|
| L1 | `PRS_L1_HCO` (also `HRC`, `PCO`, `PRC`) | `Latitude_VNIR` / `Longitude_VNIR` (also `_SWIR`) | 1000×1000 | float32 | gzip, single chunk |
| L2C | `PRS_L2C_HCO` (also `AEX`, `AOT`, `COT`, `WVM`, `PCO`) | `Latitude` / `Longitude` | 1000×1000 | float64 | contiguous |
| L2D | `PRS_L2D_HCO` (also `PCO`) | `Latitude` / `Longitude` | 1180×1188 | float64 | contiguous |

- No fill values or NaNs were found on the grid edges (fill value is `0.0`; the reader still
  drops non-finite, zero-pair and out-of-range points defensively).
- L1/L2C grids follow the swath (rotated with respect to north); L2D is a map-projected grid
  (UTM, `Epsg_Code`), so its edges are the projected rectangle, which may include no-data
  corners. Masking those would need the cube, which the light-read rule forbids.
- Reading the four edges takes ~10–40 ms per file on a local SSD.
- The `PCO` (panchromatic) swath has a 6000×6000 grid; the reader uses the `HCO` grid.

## Not seen yet

- L2B products (assumed to follow the L2C layout: `Latitude`/`Longitude` in an `_HCO` swath;
  the reader searches generically and falls back to corner attributes).
- Products delivered inside `.zip` archives (tested with zips built locally from real files).

## VNIR cube and wavelengths (used for quicklooks)

Verified on the same L1, L2C and L2D files:

- `HDFEOS/SWATHS/PRS_<level>_HCO/Data Fields/VNIR_Cube`, `uint16`, shape
  `(rows, 66, cols)` (band-interleaved by line), on the same grid as the swath's
  geolocation fields: L1 and L2C 1000 × 66 × 1000, L2D 1180 × 66 × 1188. L1 stores it as one
  gzip chunk (the whole cube is decompressed on read, about 1 s); L2C/L2D are contiguous.
- Root attribute `List_Cw_Vnir` (66 floats) gives each band's centre wavelength **in cube
  order, from long to short**: the first three entries are unused (`0`, with
  `List_Cw_Vnir_Flags` = 0), then about 977 nm down to 407 nm.
- Counting the 63 usable bands from the blue end, bands 11 / 21 / 31 are 482.5 / 559.0 /
  646.0 nm. Orbis picks the usable bands closest to 650 / 560 / 480 nm from
  `List_Cw_Vnir`, which gives exactly these, instead of hard-coding cube positions.
- No-data pixels are 0. The image's row 0 / column 0 matches `Latitude[0, 0]`, so the four
  grid corners place the quicklook on the map; L1 and L2C are in sensor geometry (rotated),
  L2D is north-up.
