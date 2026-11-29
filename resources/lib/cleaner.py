# -*- coding: utf-8 -*-
"""Clean Remove: deletes a movie, episode, music video, TV show, video file or
folder together with its subtitles, artwork, NFO and trailers, removes it from
the library and clears its cached thumbnails.

Safety rules
- Library items: the path always comes from the video library (by DBID).
- Only the video's own files are deleted ("Movie 2.srt" stays when removing "Movie.mkv").
- Nothing is removed from the library unless the video itself was deleted.
- A video source folder (or a folder that contains one) is never deleted.
- A whole folder is only deleted for a single video when no other library item
  or unrelated video lives in it.
- Deleting a whole folder or TV show always asks for confirmation; the
  "confirm" setting only applies to single videos.
"""
import json
import re
from urllib.parse import quote, unquote

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ADDON_ID = 'context.clean_remove'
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


def sources():
    return [s.get('file', '') for s in (jsonrpc('Files.GetSources', {'media': 'video'}) or {}).get('sources', [])]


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
        method, key, result_key, _, _ = LIBRARY[db_type]
        details = (jsonrpc(method, {key: dbid, 'properties': ['file']}) or {}).get(result_key)
        if not details or not details.get('file'):
            raise Refused(30011)
        return 'library', db_type, dbid, details.get('label') or label, details['file']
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


def own_folder_allowed(folder, kind_key, dbid, video_names, files):
    """True when the folder can be deleted as a whole for this single video."""
    if protected_folder(folder):
        return False
    if any(not (id_key == kind_key and item_id == dbid) for _, id_key, item_id in library_items_in(folder)):
        return False
    bases = [v.rsplit('.', 1)[0].lower() for v in video_names]
    for name in files:
        lower = name.lower()
        if is_video(name) and name not in video_names and not any(lower.startswith(b) for b in bases) \
                and 'sample' not in lower and 'trailer' not in lower:
            return False  # another, unrelated video lives here
    return True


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


def make_plan(addon):
    kind, media_type, dbid, label, path = target_from_listitem()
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

    plan = Plan(label)
    key = None
    if kind == 'library':
        _, key, _, remove, done = LIBRARY[media_type]
        plan.library = [(remove, key, dbid)]
        plan.done_string = done

    parts = stack_parts(path)
    if not all(deletable(p) for p in parts):
        raise Refused(30013)
    folder, first = split_path(parts[0])
    names = [split_path(p)[1] for p in parts]

    disc = DISC_FILES.get(first.lower())
    if disc and dir_name(folder).lower() == disc:
        folder = parent_dir(folder)  # Movie/BDMV/index.bdmv -> Movie/

    dirs, files = listdir(folder)
    # Folder named like the video ("Movie (2001)/Movie (2001).mkv"): remove the folder
    own_folder = dir_name(folder).lower() == first.rsplit('.', 1)[0].lower()
    if own_folder or disc:
        if own_folder_allowed(folder, key, dbid, names, files):
            plan.folder = folder
            plan.videos = parts
            plan.always_confirm = True
            return plan
        if disc:
            raise Refused(30014)  # a disc structure is only removed as a whole folder
        plan.note = 30015         # fell back to file mode

    plan.videos = parts
    if setting_bool(addon, 'remove_extras', True):
        for name in names:
            plan.extras += [e for e in extras_for(folder, files, name, names) if e not in plan.extras]
        for sub in dirs:  # subtitles in "Subs" / "Subtitles" folders
            if sub.lower() in ('subs', 'subtitles'):
                sub_path = folder + sub + sep_of(folder)
                _, sub_files = listdir(sub_path)
                for name in names:
                    plan.extras += extras_for(sub_path, sub_files, name, [])
                plan.empty_dirs.append(sub_path)
    if setting_bool(addon, 'remove_empty_folder', True):
        plan.empty_dirs.append(folder)
    roots = sources()  # never remove a video source folder, even if it becomes empty
    plan.empty_dirs = [d for d in plan.empty_dirs if not any(same_dir(d, r) for r in roots)]
    return plan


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
    else:
        shown = [split_path(p)[1] for p in plan.videos + plan.extras]
        more = len(shown) - 6
        lines.append(', '.join(shown[:6]) + (' ' + lang(30017) % more if more > 0 else ''))
    if plan.note:
        lines.append('[I]%s[/I]' % lang(plan.note))
    return xbmcgui.Dialog().yesno(lang(30006), '[CR]'.join(lines))


def execute(plan):
    """Returns a list of paths that could not be deleted (empty = success)."""
    failed = []
    if plan.folder:
        if plan.folder.rstrip('/\\') == xbmc.getInfoLabel('Container.FolderPath').rstrip('/\\'):
            xbmc.executebuiltin('Action(Back)')  # leave the folder before deleting it
        if not xbmcvfs.rmdir(plan.folder, True) and xbmcvfs.exists(plan.folder):
            return [plan.folder]
        cleared = [plan.folder]
    else:
        for video in plan.videos:
            if xbmcvfs.exists(video) and not xbmcvfs.delete(video):
                return [video]  # stop: keep the library entry and the extras
        for extra in plan.extras:
            if xbmcvfs.exists(extra) and not xbmcvfs.delete(extra):
                failed.append(extra)
        for folder in plan.empty_dirs:
            dirs, files = listdir(folder)
            if not dirs and not files:
                xbmcvfs.rmdir(folder)
        cleared = plan.videos + plan.extras
    for method, key, dbid in plan.library:
        jsonrpc(method, {key: dbid})
    clear_thumbnails(cleared)
    log('Removed %s (%s)' % (plan.label, plan.folder or ', '.join(plan.videos + plan.extras)))
    return failed


def run():
    addon = xbmcaddon.Addon(ADDON_ID)
    lang = addon.getLocalizedString
    name = lang(30001)
    try:
        plan = make_plan(addon)
    except Refused as reason:
        xbmcgui.Dialog().notification(name, lang(reason.args[0]), xbmcgui.NOTIFICATION_WARNING, 4000)
        return
    if (plan.always_confirm or setting_bool(addon, 'confirm', True)) and not confirm(plan, lang):
        return
    failed = execute(plan)
    if failed and (failed[0] in plan.videos or failed[0] == plan.folder):
        xbmcgui.Dialog().ok(name, '%s[CR]%s' % (lang(30018), failed[0]))
        return
    if failed:
        xbmcgui.Dialog().notification(name, lang(30019) % len(failed), xbmcgui.NOTIFICATION_WARNING, 5000)
    else:
        xbmcgui.Dialog().notification(plan.label, lang(plan.done_string), addon.getAddonInfo('icon'), 3000)
    xbmc.executebuiltin('Container.Refresh')
