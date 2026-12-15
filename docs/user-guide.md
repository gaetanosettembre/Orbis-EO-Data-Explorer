# Orbis user guide

Orbis shows which satellite products you have, where they are on Earth and where they are
stored. It **reads** the folders you add: it never moves, renames, edits or extracts into
anything in them. The one exception is deleting extra copies of a product, which happens
only if you switch it on for a folder and confirm each deletion (see
[Duplicates](#duplicates)). Its own index, cache and logs live in a separate data folder:

| System  | Data folder                                   |
|---------|-----------------------------------------------|
| Windows | `%LOCALAPPDATA%\Orbis`                        |
| macOS   | `~/Library/Application Support/Orbis`         |

## Starting Orbis

Download `Orbis-<version>.zip` from the
[releases page](https://github.com/gaetanosettembre/Orbis-EO-Data-Explorer/releases/latest)
and unzip it, for example into your Documents folder. Then:

- **Windows**: double-click `start.bat`. Because the file comes from the internet, Windows
  may ask for confirmation the first time: choose *Run* (or *More info* → *Run anyway*).
- **macOS**: double-click `start.command` (the first time, right-click it and choose *Open*
  if macOS asks for confirmation).

**The first time**, Orbis needs [uv](https://docs.astral.sh/uv/), a free tool that
downloads Python and the libraries Orbis uses, all inside your user folder. If uv is
missing, the window explains this and asks *Install uv now? [Y/n]*: press Enter to accept.
Nothing is installed without asking, and no administrator rights are needed. The first start
then takes a minute or two; later starts take a few seconds.

To update, download the new zip and unzip it in place of the old folder. The index, sources
and settings are kept, because they live in the data folder above.

(If you run Orbis from a `git clone` instead, the launcher also builds the interface, which
needs [Node.js](https://nodejs.org).)

The launcher starts Orbis and opens
<http://127.0.0.1:8000> in your browser. Keep the window open while you use Orbis; close it
(or press Ctrl+C) to stop. Starting it again while it already runs just opens the browser.

## A tour

### Sources

Add each folder that contains products: a local folder (`/Users/me/Data/PRISMA`,
`D:\PRISMA`) or a network share. On Windows, type shares as UNC paths
(`\\NASCTO\share\PRISMA`); no drive letter is needed. Then press **Scan**.

- Scans are incremental: files whose name, size and modification time have not changed are
  skipped, so a rescan of a large archive takes seconds.
- Snapshot and recycle-bin folders are skipped, so a share added from its root is indexed
  once: `#snapshot` and `#recycle` (Synology), `@Recently-Snapshot` and `@Recycle` (QNAP),
  `~snapshot` and `.snapshot` (NetApp), `.zfs` (TrueNAS), `@GMT-…` shadow copies,
  `$RECYCLE.BIN`, and any folder whose name starts with a dot.
- Sources cannot overlap: a folder that is the same as another source's, or inside it, or
  around it, is refused, because its products would be indexed twice. A mapped drive counts
  as its share, so `S:\` and `\\NASCTO\share` are the same folder when S: is mapped there.
- **Rescan automatically** queues a rescan of that folder every 10 minutes while Orbis runs
  (see [Settings](#settings-configtoml)). Use it for folders where new products arrive.
- **Check connection** tells you whether a network share can be reached right now. If a
  NAS is offline during a scan, its products stay in the index and are shown as
  *not reachable*; nothing is removed.
- **Disable** keeps a source's products but leaves it out of *Scan all* and automatic
  rescans. **Remove** deletes it and its products from the index (never from disk).

### Explore

![Explore: scenes on a globe, filters on the left, acquisition timeline and results on the right](images/explore.jpg)

- Zoomed out, each product is a dot; zoom in to see its footprint. Colours follow the
  processing level, shown in the legend; dashed outlines mark the less processed level of
  each colour.
- **Click anywhere** on the map to list every product covering that point, then pick one
  to see its details: acquisition time, cloud cover, every place it is stored, with
  **Copy path** and **Open folder**.
- Filters on the left (mission, level, date, cloud cover, source, availability, text search)
  apply to the map and the list together, and are remembered between visits. The search box
  matches product IDs, dates such as `20210107`, and folder names.
- The **timeline** above the results counts acquisitions per month (per year for long
  archives), coloured by level. Hover a bar for the numbers; drag across bars, or click one,
  to set the date filter, and **Clear dates** to remove it. It follows every other filter,
  so it always shows what you could pick.
- The detail panel shows a **true-colour preview** when one is available (PRISMA: generated
  from the VNIR bands nearest 650/560/480 nm; EnMAP: DLR's own `QL_VNIR` image). **Show on
  map** lays it over the footprint.
![A selected scene: details and true-colour preview, laid over the map](images/scene.jpg)

*Screenshots: synthetic PRISMA test files and DLR's public EnMAP example; EnMAP preview: contains modified EnMAP data © DLR 2022.
Imagery: Sentinel-2 cloudless 2016 by EOX.*

- **Go to place**, next to the map buttons, flies the map to a city or town (about 7,000
  from Natural Earth; names in English, Italian, German, French, Spanish and Portuguese
  work, so *Torino* finds Turin) or to coordinates typed as latitude, longitude:
  `41.11, 16.87`, `41.11 16.87` or `41.11N 16.87E`. Use the arrow keys and Enter to pick;
  Esc clears it. It works offline.
- **Globe / Flat** switches the projection, **Satellite / Map** the background. The address
  of a selected product (`#/explore?scene=12`) can be bookmarked or sent to a colleague who
  uses the same Orbis.

### Duplicates

Products stored more than once, for example both unzipped and as the original `.zip`, with
how much space keeping one copy of each would free. Usually one copy is enough.

Orbis can delete the extra copies for you, but only where you allow it:

1. In **Sources**, tick **Allow deleting duplicates here** for the folders where copies may
   be deleted (for example the folder of zips). It is off by default, and nothing is deleted
   when you switch it on.
2. In **Duplicates**, choose **Keep** next to the copy to keep. The other copies that may be
   deleted are ticked; untick any you want to leave.
3. Press **Delete … copies** and read the confirmation: it lists every file and what happens
   to it.

- Files on this computer go to the **Trash** (Recycle Bin on Windows), where you can
  restore them.
- On a **network share** there is no Trash: deleting is **permanent**, and you must tick a
  separate confirmation. If the share has a NAS recycle bin folder (QNAP `@Recycle`,
  Synology `#recycle`), Orbis says so; whether deleted files land there depends on the NAS
  settings.
- Before each file, Orbis checks again that the copy you keep is still there, unchanged and
  readable, and that the file to delete is still the one it indexed. If anything changed,
  it stops and asks you to rescan.
- Orbis never deletes the last copy, unpacked folders (such as unzipped EnMAP products),
  links, or anything outside the folder you added. Deleting works only in a browser on the
  computer Orbis runs on, and not while a scan is running.
- **Deleted by Orbis**, at the bottom of the page, lists every deletion; it is also in the
  log file.

### Errors

- **Files no longer found**: files a scan did not find any more (moved or deleted outside
  Orbis). **Forget** removes them from the index; nothing on disk is touched. Files on a
  source that cannot be reached, such as a NAS that is off, are not listed.
- **Scan errors**: files that looked like products but could not be read (truncated
  downloads, damaged archives). They still appear in the results list, with the date and
  level taken from their file name, but without a footprint.

### Info

The version you run, what changed in each release, the licence and credits, and where Orbis
keeps its index and log file (with **Copy path**, handy when reporting a problem). Once a day
the page asks GitHub whether a newer release exists; if so, **Info** in the menu shows an
*Update* badge and the page links to the download. Turn this off with `[updates] check =
false`. Without an internet connection nothing is shown.

## Settings (`config.toml`)

Optional. Create `config.toml` in the data folder (or pass `--config PATH`):

```toml
[server]
host = "127.0.0.1"      # see "Using Orbis from other computers"
port = 8000

[watch]
interval_minutes = 10   # rescans of folders marked "Rescan automatically"; 0 turns them off

[updates]
check = true            # the Info page asks GitHub once a day for a newer release

[[sources]]             # sources can also be declared here instead of in the interface
name = "NAS"
path = '\\NASCTO\share\PRISMA'   # single quotes: backslashes are kept as typed
watch = true
```

Restart Orbis after editing it.

## Using Orbis from other computers

> **Orbis has no login.** Anyone who can reach it on the network can browse the index, see
> file paths, add or remove sources and start scans. The scanned folders themselves are
> never modified. Only do this on a network you trust.

1. Start Orbis listening on all network interfaces: `start.bat --host 0.0.0.0` (or
   `./start.command --host 0.0.0.0`), or set `host = "0.0.0.0"` in `config.toml`.
2. Allow incoming connections when the firewall asks (Windows Defender Firewall: *Private
   networks* only; macOS: *Allow*).
3. Colleagues open `http://NAME-OR-IP-OF-THIS-PC:8000`.

**Open folder** only works in a browser on the computer running Orbis. Elsewhere use
**Copy path**: UNC paths (`\\NASCTO\share\...`) can be pasted straight into Explorer on any
Windows PC with access to the share.

## Starting Orbis automatically at login (Windows)

Run Orbis **as your own user**, never as `SYSTEM`: network shares are reached with the
credentials of the user running Orbis, and `SYSTEM` has neither your NAS credentials nor
your data folder.

In PowerShell (not as administrator), from the folder that contains `start.bat`:

```powershell
$repo = (Get-Location).Path
$uvw  = Join-Path (Split-Path (Get-Command uv).Source) "uvw.exe"   # uv without a console window
$action    = New-ScheduledTaskAction -Execute $uvw -Argument "run --locked orbis serve" -WorkingDirectory $repo
$trigger   = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings  = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "Orbis" -Action $action -Trigger $trigger -Principal $principal -Settings $settings
```

- Build the interface once beforehand (run `start.bat`), because the task does not.
- `-ExecutionTimeLimit ([TimeSpan]::Zero)` matters: by default Windows stops scheduled tasks
  after three days.
- Orbis then runs without a window; open <http://127.0.0.1:8000> when you need it. Its log
  is in `%LOCALAPPDATA%\Orbis\logs\orbis.log`.
- To stop it: Task Manager, or `Stop-ScheduledTask Orbis`. To remove it:
  `Unregister-ScheduledTask Orbis`.
- If `uvw.exe` is missing (older uv), use `uv.exe` instead; Orbis then runs in a console
  window, which you can minimise.

On macOS, add `start.command` to *System Settings → General → Login Items*; it opens a
Terminal window that keeps Orbis running.

## Troubleshooting

| Symptom | What to do |
|---|---|
| A NAS source shows *not reachable* | Open the share in Explorer or Finder first (this also stores your credentials), then press **Check connection**. On Windows use the UNC path, not a mapped drive letter: drive letters are per session and are not visible to an Orbis started at login. |
| *The index is busy* when saving a change | Another write was in progress, usually a scan. Try again a few seconds later. |
| The globe has no imagery, only coastlines | The map imagery comes from the internet (EOX and OpenStreetMap). Without a connection Orbis shows a built-in outline map; everything else works. |
| A product is listed under **Errors** | The file is usually incomplete or damaged: compare its size with the original, or download it again. Rescan afterwards. |
| A `.zip` product is slow to scan | Compressed archives are unpacked temporarily in the data folder to be read, then deleted. This needs free space about the size of one product. |
| "Address already in use" on start | Something else uses port 8000. Start with `--port 8080` or set `port` in `config.toml`. |
| Anything else | See `logs/orbis.log` in the data folder. |
