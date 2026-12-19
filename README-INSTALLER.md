# Wallpaper Scout 1.3 — Windows 11 x64

Run WallpaperScout-Setup-Windows-x64.exe. The graphical installer installs
the bundled Python runtime, AI dependencies, HEIC decoder, and portable-device
bridge. No Python installation or command prompt is needed. Launch Wallpaper
Scout from Start or the optional desktop shortcut. The installer is unsigned;
verify the accompanying SHA256 checksum before running and do not disable
Windows security features.

When you first scan an eligible photo, the app automatically downloads the
free CLIP AI weights (~600 MB) and caches them locally, without uploading your
photos. Internet access is needed for this one-time model setup. Subsequent
inference runs locally on your CPU. Keep several GB of free space for the
runtime, model and photos.

1. Connect your iPhone with a USB data cable. Unlock, tap Trust/Allow, and check
   it appears in File Explorer > This PC. Install Apple's free Apple Devices
   app from the Microsoft Store if necessary.
2. Select Strict or Balanced, resolution 1920 x 1080 and Remove similar photos.
3. Click Test first 20. Wait for the model setup and for photos to be processed.
4. If successful, click Scan / resume iPhone. The app checkpoints progress and
   retains only the top 100 qualifying photos (plus a temporary batch of 8).
   An iPhone with 9,281 photos may take hours; keep both devices awake.
5. Review and Export selected. Originals on the phone are not changed.
6. In Windows Settings > Personalisation > Lock screen > Slideshow, add the
   exported folder. For desktop background use Background > Slideshow.
7. Only after validating your exported pictures, Discard USB session to free
   the temporary cache. This leaves your exported wallpapers intact.

USB scanning is experimental. The application uses Windows Explorer's portable
device Shell interface; the actual phone must expose accessible originals.
iCloud-only photos and unsupported files may be missing. If transfers time out,
keep the phone unlocked and set transfer to Keep Originals in iPhone Photos
settings if available. Read-only copy is used; no device delete or sync
operation is attempted. Resume only with the same phone.

If the phone cannot be read directly, copy one local folder of photos at a time
from File Explorer or Windows Photos and use Add imported batch. This retains
a cumulative top 100 between batches. Do not delete originals on the phone.
The app also retains the ordinary folder scanning mode.

Aesthetic estimates and streaming duplicate detection are approximate.
Diagnostics are saved to %LOCALAPPDATA%\WallpaperScout\gui.log. Models and
USB checkpoints persist in local app data even if the app is uninstalled.


## Polish an existing wallpaper collection (new in 1.3)

Close the old app before installing the upgrade. Your existing exported folder,
USB checkpoint and downloaded model are not replaced. No USB connection, model
download or scanning is needed for this mode.

1. Open Wallpaper Scout and click **Polish photos…** on the top right.
2. Browse to your approved photos folder; only images directly in this folder
   are listed. Do not choose the temporary USB candidate cache.
3. Select Natural, Cinematic or Vibrant and Original, 16:9 or 16:10. Click
   **Use current settings for all** to set the default for the full batch.
4. Compare Original and Enhanced preview. Use Previous/Next to inspect each
   picture. Individually adjust tilt, exposure, crop/zoom; optionally turn on
   automatic straightening, or switch off auto crop and use Crop X/Y.
   Keep this photo unedited bypasses all edits for that picture. Individual
   changes are remembered while this window is open; Apply to all resets them.
5. Export polished photos. A new timestamped folder contains full-resolution
   JPEG copies at the cropped dimensions, and a CSV record. Existing originals
   and exports are not overwritten. Stop export leaves already saved copies.
6. Open the polished folder and choose it for your Windows lock screen slideshow.

The enhancement uses local image analysis (not a generative AI model).
Auto straightening and texture-based crop positioning are approximate; review
the previews especially for night skies, tilted buildings and portraits.
Previews are reduced-size approximations; inspect full-resolution exports for
noise and sharpening. No detail is generated and no upscaling occurs.
The app does not attempt to recover the rejected USB photos in this release.
