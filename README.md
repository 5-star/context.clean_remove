context.clean_remove
====================
A Kodi context menu add-on to delete a movie, TV show, episode, music video, video file or folder cleanly:
from the library **and** from the disk, together with its subtitles, artwork, NFO, trailers and cached
thumbnails. No more orphan files left behind after "Remove from library".

Requires **Kodi 20 (Nexus) or newer**.

> Files are deleted permanently. USE IT AT YOUR OWN RISK.

How it works
------------
Open the context menu on an item and choose **Clean Remove**.

**Movie, episode, music video or file:** a list shows every file in the video's folder (and in its
subfolders, two levels) with a check box. What is ticked beforehand depends on the setting. Untick
what you want to keep, press **OK**, and the add-on deletes the ticked files, removes the folders that
are left empty and removes the item from the Kodi library.

**TV show or folder (file browser):** the whole folder is deleted after a confirmation; the show, or the
library items inside the folder, leave the library.

**Favourite:** the file it points to (then remove the empty favourite with Kodi's own "Remove").

Setting *Files ticked beforehand*:

| Value | Ticked |
|-------|--------|
| Only the video | the video file(s) (all parts of a multi-part movie) |
| Video and related files (default) | the video, its subtitles (`Movie.srt`, `Movie.en.srt`, `Subs/` folders), NFO, artwork (`Movie-poster.jpg`, `.tbn`, ...), trailers (`Movie-trailer.mkv`); when the folder holds only this video, also `poster.jpg`, `fanart.jpg`, `folder.jpg`, `movie.nfo`... |
| Everything in the folder | every file listed, except other videos |

Safety
------
- The item leaves the library only after its own video was really deleted. If it cannot be deleted
  (for example a read-only network share) nothing else is changed, and if you untick the video the
  item stays in the library.
- Other videos in the same folder (`Movie 2.mkv`, other episodes) are listed in grey and are never
  ticked beforehand. If you tick one that is in the library, it leaves the library too.
- A video source folder is never deleted, and in a folder that is (or contains) a source only the
  video's own files are ticked, whatever the setting says.
- A BluRay/DVD folder is only offered when it is not shared with other videos.
- Empty folders left behind are removed (never a source folder).
- PlexKodiConnect in addon-paths mode: the Plex file path (`D:\Filmes\...`) is turned into the network share of the Plex PC (`smb://<server>/Filmes/...`, the first folder is the share, or the drive letter is) and the usual check list is shown. After deleting, the item is removed from the library and from Plex. If that share cannot be opened from Kodi, Plex deletes the item itself after a confirmation (needs "Allow media deletion" on the server).
- Not offered for streams, other addon items, archives and seasons.
- Works on local disks and network shares (`smb://`, `nfs://`) and multi-part movies (`stack://`).

Installation
------------
1. Download [5star.zip](https://www.starmovies.org/5star.zip) (the 5 Star repository)
2. Kodi: *Settings → Add-ons → Install from zip file* and pick the downloaded file
   (enable *Unknown sources* first if Kodi asks)
3. *Install from repository → 5Star Kodi addons → Clean Remove*

> **Do not install from GitHub's "Code → Download ZIP" or "Source code (zip)".** GitHub generates those files
> and the folder inside is named like `context.clean_remove-master` instead of `context.clean_remove`, so Kodi cannot install it. Use `5star.zip`
> above, or the zip in the [Releases](https://github.com/5-star/context.clean_remove/releases/latest).

> **Não instale a partir de "Code → Download ZIP" nem de "Source code (zip)" do GitHub.** Esses ficheiros são gerados
> pelo GitHub e a pasta lá dentro chama-se, por exemplo, `context.clean_remove-master` em vez de `context.clean_remove`, por isso o Kodi não
> consegue instalar. Use o `5star.zip` acima, ou o zip em [Releases](https://github.com/5-star/context.clean_remove/releases/latest).

> **Kodi 20, 21 or 22 and no new version appears?** Repository 6.4.0 and older is no longer accepted by
> these Kodi versions, so nothing updates. Install `5star.zip` again once, over the old one (settings are kept).
> [Step by step (EN/PT)](https://github.com/5-star/repository.5star#no-new-versions-appear--não-aparecem-versões-novas)
>
> **Kodi 20, 21 ou 22 e não aparece a versão nova?** O repositório 6.4.0 ou anterior já não é aceite por
> estas versões do Kodi, por isso nada atualiza. Instale o `5star.zip` outra vez, por cima do antigo (as definições mantêm-se).
> [Passo a passo (EN/PT)](https://github.com/5-star/repository.5star#no-new-versions-appear--não-aparecem-versões-novas)

Credits
-------
Luis Rodrigues, Remigijus Gaigalas (TV shows, favourites, thumbnails, Lithuanian), wabisabi926 (Chinese).

Release history
---------------
  * 7.7.0 Check list of every file in the folder; one setting for what is ticked beforehand (video / video and
    related / everything); other videos never ticked; empty folders removed.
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
