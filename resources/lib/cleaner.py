# -*- coding: utf-8 -*-
"""Clean Remove: deletes a movie, episode, music video, TV show, video file or
folder together with the files you choose, removes it from the library and
clears the cached thumbnails.

Choosing what goes
- Movie / episode / music video / file: a list of every file in its folder (and the
  first levels of its subfolders) is shown with check boxes. What is ticked
  beforehand follows the setting: only the video, the video and its related files
  (subtitles, artwork, NFO, trailers), or everything in the folder. OK deletes the
  ticked files, removes the folders that are left empty and removes the item from
  the library.
- TV show / folder: the whole folder after a confirmation.

Safety rules
- Library items: the path always comes from the video library (by DBID). For PlexKodiConnect
  items (plugin:// paths) the files are on the Plex server's PC: the Plex path (D:\\Filmes\\...) is
  mapped to the network share Kodi can open (smb://<server>/Filmes/...) and the normal check
  list is used; the item is then removed from Plex too. Without a reachable share Plex itself
  deletes the item after a confirmation.
- The item leaves the library only when its own video was really deleted.
- A video source folder is never deleted, and a folder that contains a source (or
  is one) only ticks the video's own files, whatever the setting says.
- Other videos that are not the item's own ("Movie 2.mkv") are listed but never
  ticked beforehand; if you tick them and they are in the library they leave it too.
"""
import json
import re
import urllib.request
from urllib.parse import parse_qs, quote, unquote, urlparse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ADDON_ID = 'context.clean_remove'
PLEX_ADDON = 'plugin.video.plexkodiconnect'   # PlexKodiConnect in "addon paths" mode: plugin://<this>.movies/?plex_id=...
VIDEO_EXT = ('.mkv', '.mp4', '.m4v', '.avi', '.mov', '.wmv', '.mpg', '.mpeg', '.ts', '.m2ts', '.mts',
             '.vob', '.iso', '.webm', '.flv', '.divx', '.xvid', '.3gp', '.ogm', '.rmvb', '.strm')
EXTRA_EXT = ('.srt', '.sub', '.idx', '.ass', '.ssa', '.smi', '.sup', '.vtt', '.nfo', '.jpg', '.jpeg',
             '.png', '.webp', '.tbn', '.txt')
DISC_FILES = {'index.bdmv': 'bdmv', 'video_ts.ifo': 'video_ts'}
NOT_DELETABLE = ('plugin://', 'http://', 'https://', 'upnp://', 'videodb://', 'library://', 'pvr://',
                 'rar://', 'zip://', 'archive://', 'iso9660://', 'udf://', 'bluray://', 'special://',
                 'favourites://', 'sources://', 'addons://', 'multipath://')
# media type: (details method, id key, result key, remove method, "deleted" string)
LIBRARY = {
    'movie': ('VideoLibrary.GetMovieDetails', 'movieid', 'moviedetails', 'VideoLibrary.RemoveMovie', 30002),
    'episode': ('VideoLibrary.GetEpisodeDetails', 'episodeid', 'episodedetails', 'VideoLibrary.RemoveEpisode', 30003),
    'musicvideo': ('VideoLibrary.GetMusicVideoDetails', 'musicvideoid', 'musicvideodetails',
                   'VideoLibrary.RemoveMusicVideo', 30004),
    'tvshow': ('VideoLibrary.GetTVShowDetails', 'tvshowid', 'tvshowdetails', 'VideoLibrary.RemoveTVShow', 30009),
}
# library lists checked before deleting a folder: (method, result key, id key, remove method)
LISTS = [('VideoLibrary.GetMovies', 'movies', 'movieid', 'VideoLibrary.RemoveMovie'),
         ('VideoLibrary.GetEpisodes', 'episodes', 'episodeid', 'VideoLibrary.RemoveEpisode'),
         ('VideoLibrary.GetMusicVideos', 'musicvideos', 'musicvideoid', 'VideoLibrary.RemoveMusicVideo')]


class Refused(Exception):
    """Raised with a string id explaining why nothing will be done."""


def log(msg, level=xbmc.LOGINFO):
    xbmc.log('[%s] %s' % (ADDON_ID, msg), level)


def jsonrpc(method, params=None):
    request = {'jsonrpc': '2.0', 'id': 1, 'method': method}
    if params is not None:
        request['params'] = params
    try:
        response = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    except ValueError:
        return None
    if 'error' in response:
        log('%s failed: %s' % (method, response['error']), xbmc.LOGWARNING)
        return None
    return response.get('result')


def setting_bool(addon, key, default=False):
    try:
        return addon.getSettingBool(key)
    except Exception:
        value = addon.getSetting(key).strip().lower()
        return default if value == '' else value == 'true'


# --------------------------------------------------------------------------
# Path helpers (local Windows / Unix paths and smb://, nfs://, ...)
# --------------------------------------------------------------------------
def sep_of(path):
    return '\\' if ('\\' in path and '://' not in path) else '/'


def with_sep(folder):
    return folder if folder.endswith(('/', '\\')) else folder + sep_of(folder)


def split_path(path):
    """'/a/b/c.mkv' -> ('/a/b/', 'c.mkv')"""
    index = max(path.rfind('/'), path.rfind('\\'))
    return path[:index + 1], path[index + 1:]


def parent_dir(folder):
    return split_path(folder.rstrip('/\\'))[0]


def dir_name(folder):
    return split_path(folder.rstrip('/\\'))[1]


def norm(path):
    return path.rstrip('/\\').replace('\\', '/').lower()


def same_dir(a, b):
    return norm(a) == norm(b)


def inside(path, folder):
    return norm(path).startswith(norm(folder) + '/')


def stack_parts(path):
    """stack://a.avi , b.avi -> [a.avi, b.avi] (Kodi escapes ',' as ',,')."""
    if not path.startswith('stack://'):
        return [path]
    return [part.replace(',,', ',') for part in path[8:].split(' , ')]


def listdir(folder):
    try:
        return xbmcvfs.listdir(folder)
    except Exception:
        return [], []


def is_video(name):
    return name.lower().endswith(VIDEO_EXT)


def deletable(path):
    return bool(path) and not path.lower().startswith(NOT_DELETABLE)


PLEX_ROOTS = []   # the Plex library folders as Kodi sees them (smb://...): protected like the video sources


def sources():
    found = [s.get('file', '') for s in (jsonrpc('Files.GetSources', {'media': 'video'}) or {}).get('sources', [])]
    return found + PLEX_ROOTS


def protected_folder(folder):
    """A video source folder, or a folder that contains one."""
    return any(same_dir(folder, s) or inside(s, folder) for s in sources())


def library_items_in(folder):
    """[(remove method, id key, id)] of library videos stored inside folder."""
    found = []
    for method, key, id_key, remove in LISTS:
        result = jsonrpc(method, {'properties': ['file'],
                                  'filter': {'field': 'path', 'operator': 'startswith', 'value': with_sep(folder)}})
        for item in (result or {}).get(key, []):
            if inside(item.get('file', ''), folder):
                found.append((remove, id_key, item[id_key]))
    return found


# --------------------------------------------------------------------------
# Plex (PlexKodiconnect with addon paths: the library has no file paths, the Plex server has)
# --------------------------------------------------------------------------
def plex_id_of(path):
    """The Plex rating key of a PlexKodiConnect plugin:// path, or None."""
    if not path.lower().startswith('plugin://' + PLEX_ADDON):
        return None
    ids = parse_qs(urlparse(path).query).get('plex_id')
    return ids[0] if ids and ids[0].isdigit() else None


class PlexServer(object):
    """The server PlexKodiConnect is connected to (address and token come from its settings)."""

    def __init__(self):
        try:
            settings = xbmcaddon.Addon(PLEX_ADDON)
        except RuntimeError:
            raise Refused(30033)
        host, port = settings.getSetting('ipaddress'), settings.getSetting('port') or '32400'
        self.token = settings.getSetting('accessToken') or settings.getSetting('plexToken')
        scheme = 'https' if settings.getSetting('https') == 'true' else 'http'
        # the address PKC reaches Plex at comes first: it works wherever Kodi is (LAN, VPN, Tailscale)
        self.hosts = [h for h in dict.fromkeys([host, settings.getSetting('plex_servername').strip().lower()]) if h]
        if not host or not self.token:
            raise Refused(30033)
        self.base = '%s://%s:%s' % (scheme, host, port)

    def request(self, path, method='GET'):
        req = urllib.request.Request(self.base + path, method=method,
                                     headers={'X-Plex-Token': self.token, 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                body = response.read()
        except Exception as error:
            log('Plex %s %s failed: %s' % (method, path, error), xbmc.LOGWARNING)
            return None
        try:
            return json.loads(body) if body else {}
        except ValueError:
            return {}

    def files(self, plex_id):
        """(files of the item, section id) - every part of every version."""
        result = self.request('/library/metadata/%s' % plex_id)
        try:
            item = result['MediaContainer']['Metadata'][0]
        except (TypeError, KeyError, IndexError):
            raise Refused(30033)
        found = []
        for media in item.get('Media', []):
            for part in media.get('Part', []):
                if part.get('file') and part['file'] not in found:
                    found.append(part['file'])
        return found, item.get('librarySectionID')

    def roots(self):
        result = self.request('/library/sections') or {}
        return [loc['path'] for d in result.get('MediaContainer', {}).get('Directory', [])
                for loc in d.get('Location', []) if loc.get('path')]

    def share_path(self, plex_path, min_parts=2):
        """A path of the Plex PC as Kodi can open it, or None. D:\\Filmes\\X\\a.mkv -> smb://<server>/Filmes/X/a.mkv
        (the first folder is the share), or smb://<server>/D/Filmes/X/a.mkv (the share is the drive)."""
        if plex_path.startswith('\\\\'):  # \\\\server\\share\\...
            url = 'smb://' + plex_path[2:].replace('\\', '/')
            return url if xbmcvfs.exists(url) else None
        match = re.match(r'^([A-Za-z]):[\\/]*(.*)$', plex_path)
        if not match:
            return None
        parts = [p for p in re.split(r'[\\/]+', match.group(2)) if p]
        for host in self.hosts:
            for candidate in (parts, [match.group(1).upper()] + parts):
                if len(candidate) >= min_parts:
                    url = 'smb://%s/%s' % (host, '/'.join(candidate))
                    if xbmcvfs.exists(url):
                        return url
        return None

    def delete(self, plex_id):
        """Asks Plex to delete the item and its files. True only when the item is really gone afterwards."""
        if self.request('/library/metadata/%s' % plex_id, 'DELETE') is None:
            return False
        return self.request('/library/metadata/%s' % plex_id) is None  # 404: gone

    def forget(self, plex_id, section):
        """Takes an item whose files are already deleted out of Plex. False when it is still there."""
        if self.delete(plex_id):
            return True
        if section:  # at least let Plex notice the missing files
            self.request('/library/sections/%s/refresh' % section)
        return False


class PlexPlan(object):
    """A PlexKodiConnect movie / episode: Plex deletes it, the library entry follows."""

    def __init__(self, label, server, plex_id, files, library, done_string):
        self.label, self.server, self.plex_id, self.files = label, server, plex_id, files
        self.library, self.done_string = library, done_string
        self.folder = ''
        self.note = None


def plex_plan(addon, media_type, dbid, label, plex_id):
    server = PlexServer()
    files, section = server.files(plex_id)
    if not files:
        raise Refused(30011)
    shared = [server.share_path(f) for f in files]
    if all(shared):  # Kodi can reach the files: the normal check list
        PLEX_ROOTS[:] = [r for r in (server.share_path(root, 1) for root in server.roots()) if r]
        return build_item_plan(addon, 'library', media_type, dbid, label, shared[0], (server, plex_id, section), shared)
    _, key, _, remove, done = LIBRARY[media_type]  # not reachable from here: Plex deletes it
    return PlexPlan(label, server, plex_id, files, (remove, key, dbid), done)


# --------------------------------------------------------------------------
# Plan
# --------------------------------------------------------------------------
class Plan(object):

    def __init__(self, label):
        self.label = label
        self.videos = []        # full paths, deleted first
        self.extras = []        # full paths
        self.folder = ''        # deleted recursively
        self.empty_dirs = []    # removed only if empty afterwards
        self.library = []       # [(remove method, id key, id)]
        self.done_string = 30005
        self.note = None        # string id shown in the confirmation
        self.always_confirm = False


def favourite_target():
    """Path inside a favourite: PlayMedia("smb://.../Movie.mkv")."""
    raw = unquote(xbmc.getInfoLabel('ListItem.FileNameAndPath'))
    match = re.search(r'"([^"]+)"', raw)
    return match.group(1) if match else ''


def target_from_library(db_type, dbid, label=''):
    """The same as target_from_listitem, of a library item by its id."""
    method, key, result_key, _, _ = LIBRARY[db_type]
    details = (jsonrpc(method, {key: dbid, 'properties': ['file']}) or {}).get(result_key)
    if not details or not details.get('file'):
        raise Refused(30011)
    return 'library', db_type, dbid, details.get('label') or label, details['file']


def target_from_listitem():
    """(kind, media type, dbid, label, path). kind: 'library' | 'file' | 'folder'."""
    label = xbmc.getInfoLabel('ListItem.Label')
    db_type = xbmc.getInfoLabel('ListItem.DBTYPE')
    try:
        dbid = int(xbmc.getInfoLabel('ListItem.DBID') or 0)
    except ValueError:
        dbid = 0

    if xbmc.getInfoLabel('Container.FolderPath').startswith('favourites://'):
        path = favourite_target()
        if not path or not xbmcvfs.exists(path):
            raise Refused(30011)
        details = (jsonrpc('Files.GetFileDetails', {'file': path, 'media': 'video'}) or {}).get('filedetails') or {}
        if details.get('type') in LIBRARY and int(details.get('id') or 0) > 0:
            db_type, dbid = details['type'], int(details['id'])
        else:
            return 'file', 'file', 0, label, path

    if db_type in LIBRARY and dbid > 0:
        return target_from_library(db_type, dbid, label)
    if db_type == 'season':
        raise Refused(30013)
    if xbmc.getCondVisibility('ListItem.IsFolder'):
        return 'folder', 'folder', 0, label, xbmc.getInfoLabel('ListItem.FileNameAndPath') or xbmc.getInfoLabel('ListItem.Path')
    return 'file', 'file', 0, label, xbmc.getInfoLabel('ListItem.FileNameAndPath')


def extras_for(folder, files, video_name, own_videos):
    """Files that belong to video_name: same base name + extra extension or -trailer."""
    base = video_name.rsplit('.', 1)[0]
    base_lower = base.lower()
    # Other videos sharing the prefix ("Movie" vs "Movie 2") must keep their files
    others = [f.rsplit('.', 1)[0].lower() for f in files
              if is_video(f) and f not in own_videos and f.lower().startswith(base_lower)
              and len(f.rsplit('.', 1)[0]) > len(base)
              and not re.match(r'[-_. ](trailer|sample)$', f.rsplit('.', 1)[0][len(base):].lower())]
    result = []
    for name in files:
        lower = name.lower()
        if name in own_videos or not lower.startswith(base_lower):
            continue
        rest = lower[len(base_lower):]
        if rest[:1] not in ('.', '-', '_', ' ') and rest:
            continue  # "Movie2.srt" is not an extra of "Movie"
        if any(lower.startswith(other) for other in others):
            continue
        if lower.endswith(EXTRA_EXT) or (is_video(name) and re.match(r'[-_. ](trailer|sample)\.', rest)):
            result.append(folder + name)
    return result


ART_NAME = re.compile(r'^(poster|fanart|folder|banner|clearlogo|clearart|landscape|logo|disc|discart|thumb|keyart|'
                      r'cover|backdrop|movie|tvshow)\.(jpe?g|png|webp|tbn|nfo)$', re.I)
SUB_FOLDERS = ('subs', 'subtitles', 'subtitle')
LIST_DEPTH = 2     # subfolder levels shown under the video's folder
LIST_LIMIT = 400   # entries shown at most


class ItemPlan(object):
    """A movie / episode / music video / file: the files to choose from."""

    def __init__(self, label):
        self.label = label
        self.folder = ''
        self.parts = []          # the item's own video file(s)
        self.library = None      # (remove method, id key, id) of the item itself
        self.done_string = 30005
        self.candidates = []     # [(full path, name shown)]
        self.checked = set()     # normalised paths ticked beforehand
        self.others = {}         # normalised path -> (remove method, id key, id) of the other library videos
        self.foreign = set()     # normalised paths of videos that are not the item's own nor related to it
        self.plex = None         # (server, plex id, section id) when the item comes from Plex


def key_of(path):
    return norm(path)


def list_candidates(folder):
    """[(full path, shown name)] of the files in folder and in its subfolders (a few levels)."""
    found = []

    def walk(path, shown, level):
        dirs, files = listdir(path)
        for name in sorted(files, key=str.lower):
            found.append((path + name, shown + name))
        if level < LIST_DEPTH:
            for sub in sorted(dirs, key=str.lower):
                if len(found) >= LIST_LIMIT:
                    return
                walk(path + sub + sep_of(path), shown + sub + '/', level + 1)

    walk(with_sep(folder), '', 0)
    return found[:LIST_LIMIT]


def library_files_in(folder):
    """{normalised file path: (remove method, id key, id)} of the library videos stored inside folder."""
    found = {}
    for method, key, id_key, remove in LISTS:
        result = jsonrpc(method, {'properties': ['file'],
                                  'filter': {'field': 'path', 'operator': 'startswith', 'value': with_sep(folder)}})
        for item in (result or {}).get(key, []):
            for part in stack_parts(item.get('file', '')):
                if inside(part, folder):
                    found[key_of(part)] = (remove, id_key, item[id_key])
    return found


def related_files(folder, candidates, names):
    """Normalised paths of the files that belong to the video(s) called names, found in candidates."""
    tops = [name for path, name in candidates if '/' not in name]
    related = set()
    for name in names:
        related.update(key_of(p) for p in extras_for(with_sep(folder), tops, name, names))
        for sub in SUB_FOLDERS:
            sub_path = with_sep(folder) + sub + sep_of(folder)
            sub_files = [n.split('/', 1)[1] for _, n in candidates if n.lower().startswith(sub + '/') and
                         n.count('/') == 1]
            related.update(key_of(p) for p in extras_for(sub_path, sub_files, name, []))
    return related


def build_item_plan(addon, kind, media_type, dbid, label, path, plex=None, parts=None):
    plan = ItemPlan(label)
    plan.plex = plex
    key = None
    if kind == 'library':
        _, key, _, remove, done = LIBRARY[media_type]
        plan.library = (remove, key, dbid)
        plan.done_string = done
    parts = parts or stack_parts(path)
    if not all(deletable(p) for p in parts):
        raise Refused(30013)
    folder, first = split_path(parts[0])
    names = [split_path(p)[1] for p in parts]
    disc = DISC_FILES.get(first.lower())
    if disc and dir_name(folder).lower() == disc:
        folder = parent_dir(folder)  # Movie/BDMV/index.bdmv -> Movie/
    else:
        disc = None
    if not xbmcvfs.exists(parts[0]):
        raise Refused(30011)

    plan.folder, plan.parts = folder, parts
    plan.candidates = list_candidates(folder)
    own = {key_of(p) for p in parts}
    plan.others = {k: v for k, v in library_files_in(folder).items()
                   if k not in own and not (plan.library and v[1:] == plan.library[1:])}
    related = related_files(folder, plan.candidates, names)
    videos_elsewhere = [p for p, n in plan.candidates
                        if is_video(n.rsplit('/', 1)[-1]) and key_of(p) not in own and key_of(p) not in related]
    plan.foreign = {key_of(p) for p in videos_elsewhere}
    if not videos_elsewhere:  # the folder is only this video's: its poster, fanart, folder.jpg, movie.nfo... go too
        related.update(key_of(p) for p, n in plan.candidates if '/' not in n and ART_NAME.match(n))

    mode = setting_int(addon, 'select_mode', 1)
    if protected_folder(folder):
        mode = min(mode, 1)  # a source folder is never emptied by a setting
        disc = None if mode < 2 else disc
    everything = {key_of(p) for p, _ in plan.candidates if key_of(p) not in plan.foreign}
    if disc and (plan.others or plan.foreign or protected_folder(folder)):
        raise Refused(30014)  # a disc structure is removed as a whole, and it is shared
    if disc:
        mode = 2
    plan.checked = own if mode == 0 else (own | related) if mode == 1 else everything
    return plan


def plan_folder(label, folder, library):
    folder = with_sep(folder)
    if protected_folder(folder):
        raise Refused(30024)
    plan = Plan(label)
    plan.folder = folder
    plan.library = library + [item for item in library_items_in(folder) if item not in library]
    plan.always_confirm = True
    plan.done_string = 30010
    return plan


def make_plan(addon, item=None):
    kind, media_type, dbid, label, path = target_from_library(*item) if item else target_from_listitem()
    plex_id = plex_id_of(path) if kind == 'library' and media_type in ('movie', 'episode') else None
    if plex_id:
        return plex_plan(addon, media_type, dbid, label, plex_id)
    if not deletable(path):
        raise Refused(30013)

    if media_type == 'tvshow':
        _, key, _, remove, done = LIBRARY['tvshow']
        plan = plan_folder(label, path, [(remove, key, dbid)])
        # the episodes leave the library together with the show
        plan.library = [plan.library[0]] + [i for i in plan.library[1:] if i[1] != 'episodeid']
        plan.done_string = done
        return plan
    if kind == 'folder':
        return plan_folder(label, path, [])

    return build_item_plan(addon, kind, media_type, dbid, label, path)


# --------------------------------------------------------------------------
# Thumbnails cache
# --------------------------------------------------------------------------
def image_url(path):
    """Kodi's image://video@<encoded path> form used for video thumbnails."""
    encoded = re.sub(r'%[0-9A-F]{2}', lambda m: m.group(0).lower(), quote(path, safe='!()')).replace('~', '%7e')
    return 'image://video@' + encoded


def clear_thumbnails(paths):
    removed = 0
    for path in paths:
        for prefix in (path, image_url(path)):
            result = jsonrpc('Textures.GetTextures', {'properties': ['url'], 'filter': {
                'field': 'url', 'operator': 'startswith', 'value': prefix}})
            for texture in (result or {}).get('textures', []):
                if jsonrpc('Textures.RemoveTexture', {'textureid': texture['textureid']}) is not None:
                    removed += 1
    if removed:
        log('Removed %d cached thumbnails' % removed)


# --------------------------------------------------------------------------
# Execution
# --------------------------------------------------------------------------
def confirm(plan, lang):
    lines = ['[B]%s[/B]' % plan.label]
    if plan.folder:
        lines.append('%s [B]%s[/B]' % (lang(30016), plan.folder))
        if len(plan.library) > 1:
            lines.append(lang(30025) % len(plan.library))
    elif isinstance(plan, PlexPlan):
        shown = [split_path(p)[1] for p in plan.files]
        more = len(shown) - 6
        lines.append(', '.join(shown[:6]) + (' ' + lang(30017) % more if more > 0 else ''))
        lines.append('[I]%s[/I]' % lang(30035))
    else:
        shown = [split_path(p)[1] for p in plan.videos + plan.extras]
        more = len(shown) - 6
        lines.append(', '.join(shown[:6]) + (' ' + lang(30017) % more if more > 0 else ''))
    if plan.note:
        lines.append('[I]%s[/I]' % lang(plan.note))
    return xbmcgui.Dialog().yesno(lang(30006), '[CR]'.join(lines))


def setting_int(addon, key, default=0):
    try:
        return addon.getSettingInt(key)
    except Exception:
        try:
            return int(addon.getSetting(key))
        except ValueError:
            return default


def choose(plan, lang):
    """The check list: what to delete. Returns the chosen full paths, or None when cancelled."""
    own = {key_of(p) for p in plan.parts}
    labels, preselect = [], []
    for index, (path, shown) in enumerate(plan.candidates):
        k = key_of(path)
        if k in own:
            shown = '[B]%s[/B]' % shown
        elif k in plan.foreign:
            shown = '[COLOR gray]%s  %s[/COLOR]' % (shown, lang(30030))
        labels.append(shown)
        if k in plan.checked:
            preselect.append(index)
    chosen = xbmcgui.Dialog().multiselect('%s - %s' % (lang(30006), plan.label), labels, preselect=preselect)
    if chosen is None:
        return None
    return [plan.candidates[i][0] for i in chosen]


def clean_dirs(plan, removed, roots):
    """Remove, from the deepest up, the folders the deleted files leave empty (never a video source)."""
    base = norm(plan.folder)
    dirs = set()
    for path in removed:
        folder = split_path(path)[0].rstrip('/\\')
        while norm(folder) == base or norm(folder).startswith(base + '/'):
            dirs.add(folder)
            if norm(folder) == base:
                break
            folder = parent_dir(folder).rstrip('/\\')
    gone = False
    for folder in sorted(dirs, key=len, reverse=True):
        if any(same_dir(folder, r) for r in roots):
            continue
        sub_dirs, files = listdir(with_sep(folder))
        if not sub_dirs and not files and xbmcvfs.rmdir(with_sep(folder)):
            gone = gone or norm(folder) == base
    return gone


def execute_item(plan, chosen):
    """Delete the chosen files. Returns (failed paths, the item's own video could not be deleted)."""
    own = {key_of(p) for p in plan.parts}
    order = sorted(chosen, key=lambda p: (0 if key_of(p) in own else 1 if is_video(split_path(p)[1]) else 2))
    removed, failed = [], []
    for path in order:
        if xbmcvfs.exists(path) and not xbmcvfs.delete(path):
            if key_of(path) in own:
                return [path], True  # stop: keep the library entry and the other files
            failed.append(path)
        else:
            removed.append(path)
    gone = {key_of(p) for p in removed}
    # the item leaves the library only when its own video is really gone
    if plan.library and all(key_of(p) in gone or not xbmcvfs.exists(p) for p in plan.parts):
        jsonrpc(plan.library[0], {plan.library[1]: plan.library[2]})
        if plan.plex and not plan.plex[0].forget(plan.plex[1], plan.plex[2]):
            xbmcgui.Dialog().notification(ADDON_ID, xbmcaddon.Addon(ADDON_ID).getLocalizedString(30036),
                                          xbmcgui.NOTIFICATION_WARNING, 6000)
    for k, (method, id_key, item_id) in plan.others.items():
        if k in gone:
            jsonrpc(method, {id_key: item_id})
    roots = sources()
    if clean_dirs(plan, removed, roots) and plan.folder.rstrip('/\\') == xbmc.getInfoLabel('Container.FolderPath').rstrip('/\\'):
        xbmc.executebuiltin('Action(Back)')
    clear_thumbnails(removed)
    log('Removed %s (%d files)' % (plan.label, len(removed)))
    return failed, False


def execute_folder(plan):
    """A whole folder (TV show / folder): returns the paths that could not be deleted (empty = success)."""
    if plan.folder.rstrip('/\\') == xbmc.getInfoLabel('Container.FolderPath').rstrip('/\\'):
        xbmc.executebuiltin('Action(Back)')  # leave the folder before deleting it
    if not xbmcvfs.rmdir(plan.folder, True) and xbmcvfs.exists(plan.folder):
        return [plan.folder]
    for method, key, dbid in plan.library:
        jsonrpc(method, {key: dbid})
    clear_thumbnails([plan.folder])
    log('Removed %s (%s)' % (plan.label, plan.folder))
    return []


def run(item=None):
    """item: (media type, dbid) of the library, when it is not the focused one."""
    addon = xbmcaddon.Addon(ADDON_ID)
    lang = addon.getLocalizedString
    name = lang(30001)
    try:
        plan = make_plan(addon, item)
    except Refused as reason:
        xbmcgui.Dialog().notification(name, lang(reason.args[0]), xbmcgui.NOTIFICATION_WARNING, 4000)
        return
    if isinstance(plan, PlexPlan):
        if not confirm(plan, lang):
            return
        if not plan.server.delete(plan.plex_id):
            xbmcgui.Dialog().ok(name, lang(30034))  # nothing is removed from the library: Plex still has it
            return
        jsonrpc(plan.library[0], {plan.library[1]: plan.library[2]})
        log('Removed %s through Plex (%d files)' % (plan.label, len(plan.files)))
        xbmcgui.Dialog().notification(plan.label, lang(plan.done_string), addon.getAddonInfo('icon'), 3000)
        xbmc.executebuiltin('Container.Refresh')
        return
    if isinstance(plan, ItemPlan):
        chosen = choose(plan, lang)
        if not chosen:
            return
        failed, blocked = execute_item(plan, chosen)
        if blocked:
            xbmcgui.Dialog().ok(name, '%s[CR]%s' % (lang(30018), failed[0]))
            return
        kept = plan.library and not any(key_of(p) in {key_of(c) for c in chosen} for p in plan.parts)
        if failed:
            xbmcgui.Dialog().notification(name, lang(30019) % len(failed), xbmcgui.NOTIFICATION_WARNING, 5000)
        elif kept:
            xbmcgui.Dialog().notification(plan.label, lang(30031), xbmcgui.NOTIFICATION_WARNING, 4000)
        else:
            xbmcgui.Dialog().notification(plan.label, lang(plan.done_string), addon.getAddonInfo('icon'), 3000)
        xbmc.executebuiltin('Container.Refresh')
        return
    if not confirm(plan, lang):  # a whole folder or TV show always asks
        return
    failed = execute_folder(plan)
    if failed and failed[0] == plan.folder:
        xbmcgui.Dialog().ok(name, '%s[CR]%s' % (lang(30018), failed[0]))
        return
    xbmcgui.Dialog().notification(plan.label, lang(plan.done_string), addon.getAddonInfo('icon'), 3000)
    xbmc.executebuiltin('Container.Refresh')
