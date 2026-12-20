# Wallpaper Scout 1.4 — Windows 11 x64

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


## Discover potential (new in 1.4)

Use the Discover potential button at the top of the main window, not the legacy
iPhone scan. The old scan and Photo Polish remain available. Your saved 1.2/1.3
copies and USB checkpoint are not overwritten.

1. Optional: Learn from favourites; choose the folder containing the 66 photos
   you approved. They become examples, not additional output candidates.
2. Scan / resume iPhone (or Test 20) after unlocking and trusting the phone.
   Alternatively add a local photo folder. A first scan is necessary because
   the old USB scan did not keep rejected photographs or their scores.
   The new scanner includes portrait and square images, food and people.
   It analyses each original plus a proposed enhanced laptop crop and phone
   crop with the cached CLIP model. Initial processing can take longer than
   the old scan. No image leaves your laptop. The model is free.
3. The private SQLite index in local app data stores reduced-size previews,
   scores, embeddings, source references and content hashes. This can occupy
   hundreds of MB for thousands of photos, not full-resolution originals.
   Stop and resume without retransferring already indexed photos. Do not delete
   the index if you want to keep this ability. New device files are indexed on
   a scan; changed/disconnected sources may require their original file again.
4. Switch screen aspect, subject, similar-photo grouping, minimum crop size,
   and whether to include possible screenshots. The top 300 shown are ranked
   from all indexed photos; Show all ranked reveals the rest. Changing filters
   resets selection to the first 100. Like/dislike updates the ranking using
   a simple embedding-based taste model; Reset feedback clears ratings. The
   taste model is approximate, not a trained personal neural network.
5. Compare original and wallpaper previews. The clock is illustrative, never
   added to export. This is not an iPhone depth-effect segmentation engine.
   Crop suggestions consider texture, visual continuity, negative space and
   relative aesthetic estimates. Real-world aesthetic accuracy is untested.
6. Select best 100 or toggle individual candidates. Export selected. Connect the
   same iPhone for USB items: the tool enumerates source references and copies
   only selected full-resolution originals, verifying content hashes before
   saving polished JPEG copies to a new folder. Original files are not modified.
   Local files need to remain at the indexed paths. For manual crop or tilt
   refinements, open a copy in the Photo Polish mode.
7. The USB completion shows photos, videos and other files exposed by Windows.
   This cannot access photographs that iPhone does not expose through USB,
   including cloud-only items; it cannot promise 9,281 files. Test/stop counts
   are partial. Physical USB was not tested on the Windows build runner.

The old USB mode no longer refuses an entire saved checkpoint just because an
app-owned candidate file was removed; it omits missing files on review.
