# Changelog

## Unreleased

- **Snapshots are no longer indexed.** Scanning a NAS share from its root skipped Synology's
  `#snapshot` but went through QNAP's `@Recently-Snapshot`, so every snapshot added another
  copy of each product. Snapshot and recycle-bin folders of QNAP, NetApp, TrueNAS and Samba
  shadow copies are now skipped too, whatever their capitalisation.
- **Overlapping sources are refused.** A source folder that is the same as another source's,
  inside it or around it is refused with the reason, also when one is typed as a mapped
  drive (`S:\`) and the other as its UNC path.
- **Changes during a scan.** Adding or editing a source while a NAS scan ran could fail with
  *500 Internal Server Error* (the scan kept the index locked for minutes). The scan now
  saves after each file, and if the index is still busy the server answers *503* with a
  message to try again.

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
