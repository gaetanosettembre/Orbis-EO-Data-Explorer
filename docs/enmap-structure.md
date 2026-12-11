# EnMAP product structure: verified findings

Verified on DLR's public example products (Tyrol, Austria, datatake 1049, 12 June 2022:
L1B, L1C and L2A, processor version 01.05.06), downloaded from
<https://www.enmap.org/data_tools/exampledata/>. The example zips are not stored in this
repository; tests use synthetic files that mirror the layout below.

## Container

- A product is a folder named
  `ENMAP01-____<level>-DT<datatake:10>_<start:YYYYMMDDTHHMMSS>Z_<tile:3>_V<version:6>_<processed>Z`,
  e.g. `ENMAP01-____L2A-DT0000001049_20220612T105735Z_028_V010506_20260529T090933Z`.
- The zip **file name is arbitrary** (the examples are `Tyrol_Austria_L2A.zip`); all members
  are deflated and sit inside the product folder. Orbis therefore recognises zips by their
  member list, and also accepts unpacked folders (it indexes the `-METADATA.XML` file).
- Files per product: `-METADATA.XML` (~4.4 MB), `-HISTORY.XML`, the spectral image as
  `-SPECTRAL_IMAGE.BSQ` + `.HDR` (L1B: separate `_VNIR` and `_SWIR` files), and quicklooks
  `-QL_VNIR.TIF`, `-QL_SWIR.TIF`, `-QL_PIXELMASK*.TIF`, `-QL_QUALITY_*.TIF`.

## METADATA.XML (root element `level_X`)

| What | Path | Example |
|---|---|---|
| Product name | `metadata/name` | product folder name + `-METADATA.XML` |
| Level | `base/level` | `L1B`, `L1C`, `L2A` |
| Start / stop | `base/temporalCoverage/startTime`, `stopTime` | `2022-06-12T10:57:35.160668Z` |
| Scene corners | `base/spatialCoverage/boundingPolygon/point` | `frame` = `upper_left`, `lower_left`, `lower_right`, `upper_right`, `upper_left` (repeated), `center`; `latitude`, `longitude` in degrees |
| Orthorectified image corners | `specific/spatialCoverageOfOrthoScene/boundingPolygon` | same structure; corners of the map-projected raster (present in all three levels) |
| Cloud cover | `specific/qualityFlag/cloudCover` | `3` (percent; also `hazeCover`, `cirrusCover`, `snowCover`, `waterCover`) |
| Sun angles | `specific/sunElevationAngle/center`, `sunAzimuthAngle/center` | `65.767`, `169.297` (per-corner values too) |
| Orbit | `specific/orbitNo`, `specific/orbitDirection` | `1058`, `DESCENDING` |
| Processing | `processing/correctionType`, `mapProjection`, `productFormat` | `Land_Mode`, `UTM_Zone_of_Scene_Center`, `BSQ+Metadata` |

The spectral image has 224 bands (91 VNIR + 133 SWIR, `int16`, background `-32768`); L1C
and L2A are on a UTM grid (1259 × 1216 pixels at 30 m here), L1B is in sensor geometry
(1000 × 1024).

## Quicklook

`-QL_VNIR.TIF` is DLR's own true-colour RGB: GeoTIFF, `uint8`, 4 samples stored planar
(RGB + unassociated alpha, alpha 0 outside the image), deflate-compressed, same size as the
spectral image. Orbis uses it as is (no band selection needed) and places it on the map with
the scene corners (L1B, sensor geometry) or the orthorectified image corners (L1C, L2A).
