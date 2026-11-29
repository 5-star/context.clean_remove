context.clean_remove
====================
A Kodi context menu add-on to delete a movie, TV show, episode, music video, video file or folder cleanly:
from the library **and** from the disk, together with its subtitles, artwork, NFO, trailers and cached
thumbnails. No more orphan files left behind after "Remove from library".

Requires **Kodi 20 (Nexus) or newer**.

> Files are deleted permanently. USE IT AT YOUR OWN RISK.

How it works
------------
Open the context menu on an item and choose **Clean Remove**. The confirmation lists exactly what is
going to be deleted.

| Item | What is deleted |
|------|-----------------|
| Movie / episode / music video / file | the video and the files with the same name (see below) |
| Video in a folder with the same name (`Amelie (2001)/Amelie (2001).mkv`) | the whole folder (`.actors`, extrafanart, ...) |
| TV show | the whole show folder, and the show leaves the library |
| Folder (file browser) | the whole folder; library items inside it leave the library |
| Favourite | the file it points to (then remove the empty favourite with Kodi's own "Remove") |

Files with the same name as the video (*Also delete subtitles, artwork, NFO and trailers*):
subtitles (`.srt .sub .idx .ass .ssa .smi .sup .vtt`, also `Movie.en.srt`, `Movie.pt.forced.srt` and inside
`Subs` folders), `Movie.nfo`, artwork (`Movie-poster.jpg`, `Movie-fanart.jpg`, `Movie-clearlogo.png`, `Movie.tbn`, ...)
and trailers (`Movie-trailer.mkv`).

Safety
------
- Only the video's own files: removing `Movie.mkv` keeps `Movie 2.mkv` and `Movie 2.srt`.
- The library entry is only removed after the video was really deleted. If it cannot be deleted
  (for example a read-only network share) nothing is changed.
- A video source folder, or a folder containing one, is never deleted.
- A folder named like the video is only deleted when no other library item or unrelated video lives in it;
  otherwise only the video's files are deleted and the confirmation says so.
- *Confirm before removing* can be turned off for single videos; deleting a whole folder or TV show always asks.
- Not offered for streams, addon items (e.g. PlexKodiConnect), archives and seasons.
- Works on local disks and network shares (`smb://`, `nfs://`), multi-part movies (`stack://`) and BluRay/DVD folders.

Settings
--------
- *Confirm before removing* (single videos)
- *Also delete subtitles, artwork, NFO and trailers*
- *Remove empty folder* – the folder left empty after deleting (never a source folder)

Installation
------------
Install the 5 Star repository (https://www.starmovies.org/5star.zip) with
*Settings → Add-ons → Install from zip file*, then *Install from repository → 5Star Kodi addons → Clean Remove*.

Credits
-------
Luis Rodrigues, Remigijus Gaigalas (TV shows, favourites, thumbnails, Lithuanian), wabisabi926 (Chinese).

Release history
---------------
  * 7.6.0 Safety review: only the video's own files, library kept when deletion fails, sources protected,
    confirmation lists what is deleted, network shares, stacks and discs, Portuguese translations.
  * 7.5.2 Chinese translation.
  * 7.5.1 Fix: file and folder deletion.
  * 7.5.0 Add delete Thumbnails.
  * 7.4.0 Add delete TV Shows.
  * 7.3.0 Add delete from favourites.
  * 7.2.0 Fix lithuanian translation. Add confirm setting.
  * 7.1.0 Fix open the parent folder. Fix delete empty folder.
  * 7.0.0 Fix. Add Lithuanian translation.
  * 6.0.0 Kodi 19
  * 1.0.2 Update to Kodi 18
  * 1.0.1 Initial release
