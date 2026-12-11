# Changelog

## 0.2.0

First downloadable release.

- **Easier to start.** Download `Orbis-0.2.0.zip` from the release, unzip it and
  double-click `start.bat` (Windows) or `start.command` (macOS). The interface comes
  prebuilt, so Node.js is no longer needed. If uv is missing, the launcher explains what it
  is and offers to install it.
- **EnMAP.** L1B, L1C and L2A products, zipped (with any file name) or unpacked: footprint,
  acquisition time, level, cloud cover and DLR's own preview image.
- **Previews.** The scene panel shows a true-colour preview, and **Show on map** lays it
  over the footprint. PRISMA previews are made during the scan from the VNIR bands nearest
  650, 560 and 480 nm; scenes indexed before this version get theirs on the next scan.
- **Acquisition timeline.** A monthly histogram above the results, coloured by level;
  drag across it to set the date filter.
- Zips whose names no reader recognises are looked inside once and remembered, so they are
  not reopened on every scan.
- Frontend unit and end-to-end tests; CI runs the browser tests on Windows.

## 0.1.0

First version: PRISMA L1, L2B, L2C and L2D (`.he5` and `.zip`), incremental read-only scans
of local and network folders, globe and flat map with filters, duplicates and errors pages,
automatic rescans, offline basemap, launchers for Windows and macOS.
