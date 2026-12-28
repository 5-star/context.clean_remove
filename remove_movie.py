# -*- coding: utf-8 -*-
"""Clean Remove of a library movie, asked for by another add-on (myKodi): RunScript(this file, movie id, state).
state: a property of the Home window that says 'open' meanwhile and is cleared at the end."""
import sys

import xbmcgui

from resources.lib.cleaner import run

if __name__ == '__main__':
    home, state = xbmcgui.Window(10000), sys.argv[2] if len(sys.argv) > 2 else ''
    try:
        if state:
            home.setProperty(state, 'open')
        if len(sys.argv) > 1 and sys.argv[1].isdigit():
            run(('movie', int(sys.argv[1])))
    finally:
        if state:
            home.clearProperty(state)
