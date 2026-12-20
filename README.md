# Wallpaper Scout — Windows 11

Select the best scenic wallpaper photographs from a local folder. Designed for
large iPhone / Google Photos exports, including JPEG, PNG, WebP, HEIC/HEIF,
and common other still-photo formats. No paid APIs, account or API key.


## NEW in version 1.1 — scan an iPhone directly over USB

**Recommended for a library of 9,281 photos. No Google Photos export required.**

1. Extract this new ZIP. If you already installed the previous version, you can
   close it and use this new version's START.bat instead. A fresh extraction
   has its own Python environment. To reuse an existing installation, close
   Wallpaper Scout and copy the new ZIP's app files over the old app files,
   leaving the existing .venv in place. START.bat checks the updated setup
   marker and installs the USB dependency when needed. Do not move a .venv.
2. Install **Apple Devices** from the Microsoft Store if your PC doesn't
   already recognize the iPhone. Apple recommends this for Windows USB import:
   https://support.apple.com/en-us/120267
3. Plug the iPhone into the laptop with a USB data cable, unlock it, tap Trust
   or Allow if asked, and verify that File Explorer → This PC → Apple iPhone
   opens and shows Internal Storage. No photo transfer or sync is needed here.
   Close other photo-import programs while scanning.
4. If the option is available, on the iPhone under Settings → Apps → Photos
   (or Settings → Photos on older iOS), choose **Keep Originals** for
   transfer to Mac or PC. This avoids on-the-fly conversion and size mismatches.
   The app supports HEIC itself. Do not change camera capture format.
5. Launch START.bat. Internet is needed only for dependencies and first AI
   model download, not image analysis.
6. Set your filters before beginning: Strict / Balanced, resolution, and
   near-duplicate removal. Strict may keep fewer than 100 photos.
7. Click **Test first 20**. This processes up to 20 newly encountered accessible
   photographs (not 20 guaranteed wallpapers) and saves the checkpoint.
   Even zero retained candidates is possible if the first 20 are unsuitable.
   Check that the processed count rises. A transfer error is shown rather than
   silently pretending a copy completed.
8. If the test works, click **Scan / resume iPhone**. It skips previously
   completed files identified by device path, size and modification metadata
   and continues with the same filters. Keep both devices powered and the
   phone unlocked during scanning. Prevent the laptop from sleeping.
9. Review the ranked photographs. Choose Export selected to make up to 100
   full-resolution JPEG wallpaper copies. The phone no longer needs to be
   connected to review/export already retained files.
10. Point Windows Settings → Personalisation → Lock screen → Slideshow at
    the new exported folder (or Background → Slideshow for desktop wallpaper).
    After confirming you have your exports, use **Discard USB session** to
    clear the temporary copies and checkpoint.

### What happens to storage

The app enumerates Explorer's virtual iPhone storage, not a drive letter.
It transfers one file at a time into a dedicated temporary directory,
processes batches of up to eight using the local CLIP model, and keeps at most
100 highest-ranked, qualifying, nonduplicate photographs after each batch.
There may be up to eight extra files while a batch is being evaluated; after
a failed or interrupted transfer, temporary copy artifacts may remain until
the app reopens the session. Only the app-owned temporary copies are pruned.
No delete, move, write or sync operation is sent to the iPhone.

The retained photos and small checkpoint are in
`%LOCALAPPDATA%\WallpaperScout\usb-session`. They persist across app restarts
so you can unplug and continue later. Export creates separate JPEG copies, so
budget disk space for both the retained originals and exports, plus the AI
environment (several GB). If a photo is unusually large it takes more disk
space. Keep the checkpoint until you've verified your exports.

The USB mode is sequential and may take several hours or more for thousands of
photos. It does not transfer the entire library permanently, but it does need
to read each accessible image across USB to judge it. Windows can be slow
enumerating devices. The progress counter is the number of successfully
processed items, not the iPhone Photos app's total; cloud-only items,
unsupported formats, videos and unreadable images may be absent.
The app cannot guarantee that all 9,281 are exposed by the device.
If iCloud Photos has optimized storage, Apple notes full-resolution originals
must first be made available on the iPhone before Windows import.

### Stop, resume, or review

- Stop finishes the current settled transfer/batch when possible. A Windows
  copy operation may take up to 90 seconds to settle; device enumeration and
  AI loading may also take time before Stop takes effect.
- Disconnection or transfer timeout saves completed work. Reconnect the same
  iPhone and select Scan / resume iPhone. The saved checkpoint matches the
  device display name, file paths and metadata; it is not a hardware serial
  number, so **do not resume on another phone with the same name**.
- Review saved USB photos opens the last retained set even with no phone.
- USB filters are fixed for a session because rejected files were discarded.
  To change the filter settings, export any existing results, explicitly
  Discard USB session and set the new filters before starting again.
- To compare a 100-photo set without near-duplicate removal, start a new
  session with that option switched off. The streaming duplicate heuristic
  is approximate; unusually similar images may be grouped, and a rejected
  alternate cannot be recovered without a fresh scan.
- Do not run two copies of Wallpaper Scout against the same checkpoint.

### If Windows USB access fails: import one folder at a time

This fallback avoids needing the entire phone library on the PC at once.
If the direct session already has candidates, export them first, then discard
the USB session. Direct and manual sources intentionally cannot be combined
in the same checkpoint.

1. Open File Explorer → This PC → Apple iPhone → Internal Storage, or use the
   Windows Photos app's Import option.
2. Copy a manageable folder/group of photos into an ordinary local folder.
   **Copy, never move; leave any delete-after-import option off.**
3. Click **Add imported batch** and select that local folder.
4. After the batch completes, the app's own cumulative top 100 are saved.
   Confirm the count/results before optionally deleting YOUR local imported
   batch folder yourself. Do not delete photos on the phone.
5. Repeat for the next imported folder. Use distinct local folder paths when
   possible. The app accumulates the strongest candidates across batches.
   It does not delete any user-imported folder itself.

Ordinary Browse → Scan photos continues to work as before for local folders.

### Testing and limitations

The scan bridge uses Microsoft's Shell Folder.CopyHere interface. Since it
does not return a completion event, the bridge checks file appearance, byte
size if available, stability and whether it can open the copied file before
processing. Some portable devices may expose different names/properties,
deny the request or not honor suppression flags; Windows itself may show a
copy dialog. Physical iPhone/Windows testing is required to establish
compatibility with your exact phone, iOS version, cable and driver.

The Windows COM bridge, physical iPhone transfers, HEIC decoding with actual
iPhone files, real CLIP model loading and Windows UI were not exercised in this
Linux build environment. The automated tests simulate a USB source using local
files and stub AI scoring. They verify bounded retention, the highest-ranked
candidates, resumption after test/disconnect/cancel, duplicate rejection, export
mapping, fallback imports and unchanged source file hashes. Run on your PC:
`.venv\Scripts\python.exe -m unittest -v test_engine test_usb`.

---

## 1. Alternative: scan a whole local folder

**Google Photos (recommended if your backup is complete):**

1. Open https://takeout.google.com/ on your laptop.
2. Deselect all products and tick **Google Photos** only.
3. Choose a one-time ZIP export and create the export. Google sends a link when ready.
4. Download each ZIP and extract them into a common parent directory, e.g.
   `D:\PhotoLibrary\Takeout-Part1`, `D:\PhotoLibrary\Takeout-Part2`.
5. Select `D:\PhotoLibrary` in Wallpaper Scout. It scans nested folders and
   ignores Google Takeout JSON metadata and video files.

**iPhone instead:** connect the iPhone with a USB data cable, unlock it and
allow/trust the PC if asked. In the Windows Photos app choose Import → connected
device and import to a folder. Choose that local folder in Wallpaper Scout.
If you use both sources, put the two folders under one common directory.
You don't need to use both if Google Photos contains all the same pictures.

Do not point the app at a ZIP; extract it first. Check available disk space:
Takeout archives, extracted photos and model files all need storage.

## 2. Launch on Windows

1. Extract the downloaded Wallpaper Scout ZIP into a normal writable folder,
   e.g. Documents\WallpaperScout. Do not run it inside a ZIP viewer.
2. Install **64-bit Python 3.12 or 3.11** from https://www.python.org/downloads/
   if you don't already have one. Enable the Python launcher; the standard
   installer includes it and Tkinter. Python 3.13+ is not used by this release.
3. Double-click **START.bat**. The first setup installs PyTorch (CPU), Transformers,
   Pillow, NumPy and HEIC support into a private .venv folder.
4. When the app opens, browse for the photo folder and select **Scan photos**.
   The first AI scan downloads the free CLIP model to your computer (~600 MB
   for model weights, plus software dependencies). Keep internet connected
   during first setup and first AI loading; allow several GB of free disk space.
   Subsequent scans use cached weights locally and need no internet.

No administrator privileges should be needed for the app itself. If Windows shows
an unsigned-script warning, inspect START.bat and its source before running.
Do not disable Windows security features.

## 3. Scan and select

- Default settings: **Strict**, minimum **1920 × 1080**, near-duplicate check,
  and automatically select up to **100** of the strongest candidates.
- Let the scan finish; CPU-only processing can take a long time for thousands
  of photos. Stop safely after the current batch. Previously saved analyses
  are reused when you scan again, unless the source file has changed.
- Ranked previews show a wallpaper suitability estimate, dimensions and
  predicted scene. Click a thumbnail for a larger view with score details.
- Uncheck a photo to exclude it. Check another to include it; use Next to
  browse up to 300 candidates. Select top restores the chosen target count.
- If there are too few matches, change Strict to Balanced or Broad, or choose
  1600 × 900 or 1280 × 720. Changing filters resets the default selection.
- Strict selection intentionally does not fill the quota with unsuitable photos
  when there are fewer than 100 matches.

## 4. Export and set a slideshow

Choose an output folder and click **Export selected**. Confirm the copy operation.
A fresh Wallpapers-YYYYMMDD-HHMMSS subfolder is created every time.
Click **Open export** to find it. Files are named in ranked order (001.jpg etc.).
The app creates full-resolution quality-95 JPEG copies (including HEIC conversion)
without cropping; metadata is not carried over. Original files are read-only
to this app and are never renamed, deleted or overwritten. selection.csv maps
new filenames to original paths.

For the Windows 11 lock screen go to Settings → Personalisation → Lock screen,
set Personalise your lock screen to Slideshow, then add the newly exported
folder. If you want a desktop wallpaper slideshow instead, go to Personalisation
→ Background → Slideshow and select the same folder.

## What the AI does and doesn't do

- Uses OpenAI CLIP ViT-B/32 locally (downloaded from Hugging Face; no OpenAI API).
  Compares each photo against scenic and unwanted-content descriptions, and
  attractive versus ordinary composition descriptions.
- Scores scenic match (48%), estimated aesthetic quality (31%), technical
  quality (15%) and 16:9 suitability (6%). Aesthetic ratings are **heuristic**
  estimates from image/text similarity, not a professionally trained aesthetic
  rating model. They're not calibrated confidence probabilities.
- Night-sky and astrophotography prompts are included. Photos are letterboxed
  for scoring to preserve framing. Original image dimensions and EXIF rotation
  are used. Generally rejects portrait, low-resolution and non-scenic images.
  Some photos with people, screenshots, or clutter may slip through.
- Near-duplicate detection uses a perceptual difference hash, aspect ratio and
  a color comparison. It may miss crops, edits or substantially altered copies,
  and can sometimes group similar scenery. Disable it if you'd like alternatives.
- A local SQLite cache stores image paths and numerical scores, not photo pixels.
  It lives in %LOCALAPPDATA%\WallpaperScout\analysis.sqlite3. You can delete
  that file while the app is closed to clear previous analysis.
- It does not access Google Photos or your iPhone directly, upload photo contents,
  run a cloud service or need any paid API. Only model/dependency downloads
  require a connection. Do not send selection.csv elsewhere if path privacy matters.

## Troubleshooting

- Setup window reports Python missing: install 64-bit 3.12 or 3.11 and retry.
- Setup/download fails: check network connection and free disk space; run START.bat
  again. It resumes installation. If the environment is corrupted, close the app
  and remove only its .venv directory, then run START.bat.
- First scan seems slow: CPU inference and initial model download can be slow.
  The launch console may show download progress. Photo inference occurs in batches.
- Unreadable photos: ensure files are fully downloaded and extracted, rather than
  cloud placeholders; unsupported/corrupt images are skipped.
- If no candidates are shown, use Balanced and a lower resolution; if there are
  too many mediocre photos, use Strict and manually remove exceptions.

## Developer verification

Source files are included for transparency. Tests cover file discovery, resolution
and orientation, fake semantic scores, duplicate handling, cache reuse, cancellation,
safe export and unchanged original bytes. Run with installed dependencies using
`.venv\Scripts\python.exe -m unittest -v test_engine`.
The actual model download/inference and Windows GUI were not exercised in the
build environment, so first-run setup on your specific PC remains to be verified.


## Version 1.3: Photo polish

See README-INSTALLER.md for the separate local enhancement workflow. The ranking and USB scanning algorithms are unchanged.


## Version 1.4: Discover potential

See README-INSTALLER.md for the new persistent discovery index and screen-aware ranking. This is a separate mode from the legacy USB scan.
