# -*- coding: utf-8 -*-
"""
    Copyright (C) 2014-2020 OSMC (KodeKarnage)

    This file is part of script.module.osmcsetting.apfstore

    SPDX-License-Identifier: GPL-2.0-or-later
    See LICENSES/GPL-2.0-or-later for more information.
"""

import json
import os
import socket
import subprocess
import threading
import time
import traceback
from contextlib import closing
from io import open

import xbmcaddon
import xbmcgui
import xbmcvfs
from osmccommon.osmc_language import LangRetriever
from osmccommon.osmc_logging import StandardLogger
from osmccommon.osmc_logging import clog

from . import apf_apt
from .apf_icons import IconCache
from .apf_class import APFListItem
from .apf_gui import APFGui
from .apf_gui import LISTS_PROPERTY

ADDON_ID = "script.module.osmcsetting.apfstore"
ADDON_DATA = xbmcvfs.translatePath('special://userdata/addon_data/%s/' % ADDON_ID)

log = StandardLogger(ADDON_ID, os.path.basename(__file__)).log

STALE_AFTER = 24 * 60 * 60                      # refresh package lists older than this,
ASK_AGAIN_AFTER = 60 * 60                       # but ask at most this often
ASKED_PROPERTY = 'OSMC_apfstore_lists_asked'    # when the store last asked, this session


class APFStore(object):
    """ The App Store: lists the apps APT knows of (see apf_apt), and hands
        installs and removals to the update service """

    def __init__(self, addon=None):

        self._addon = addon
        self._lang = None
        self.icons = IconCache(os.path.join(ADDON_DATA, 'icons'))
        self.icon_lock = threading.Lock()

        # do not proceed if the version is alpha
        if self.check_for_unsupported_version() == 'alpha':
            return

        self.touch_addon_data_folder()
        self.forget_old_settings()

        try:
            apps = apf_apt.list_apps(apf_apt.device_from_cmdline())
        except Exception:
            log('Failed to read the App Store apps from APT: %s' % traceback.format_exc())
            return

        self.apf_dict = self.generate_apf_dict(apps)

        self.apf_gui = self.create_apf_store_gui(self.apf_dict)

        self.request_list_refresh()

        self.retrieve_icons()

        self.apf_gui.doModal()

        # however the window was closed
        self.apf_gui.closing = True

    @property
    def addon(self):
        if not self._addon:
            self._addon = xbmcaddon.Addon(ADDON_ID)
        return self._addon

    def lang(self, value):
        if not self._lang:
            retriever = LangRetriever(self.addon)
            self._lang = retriever.lang
        return self._lang(value)

    def check_for_unsupported_version(self):
        """ Checks if this version is an Alpha, prevent updates """

        with open(os.devnull, 'w') as fnull:
            process = subprocess.call(['/usr/bin/dpkg-query', '-l', 'rbp-mediacenter-osmc'],
                                      stderr=fnull, stdout=fnull)

        if process == 0:
            _ = xbmcgui.Dialog().ok(self.lang(32017),
                                    '[CR]'.join([self.lang(32018), self.lang(32019)]))
            return 'alpha'

        return 'proceed'

    @clog(logger=log)
    def request_list_refresh(self):
        """ Ask the update service to refresh the package lists in the background
            when they are more than a day old, or their age is unknown. The store
            opens with what it has meanwhile. Asks at most once an hour, so a
            refresh that cannot finish (offline, a source that always fails) is
            not tried again every time the store opens. """
        updated = apf_apt.lists_updated()
        now = time.time()
        if updated is not None and now - updated < STALE_AFTER:
            return False

        home = xbmcgui.Window(10000)
        try:
            if now - float(home.getProperty(ASKED_PROPERTY)) < ASK_AGAIN_AFTER:
                return False
        except ValueError:
            pass

        home.setProperty(ASKED_PROPERTY, str(now))
        home.setProperty(LISTS_PROPERTY, 'requested')

        message = json.dumps(('update_lists', {})).encode('utf-8')
        try:
            with closing(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)) as open_socket:
                open_socket.connect('/var/tmp/osmc.settings.update.sockfile')
                open_socket.sendall(message)
        except Exception:
            log('Could not ask the update service to refresh the lists: %s' %
                traceback.format_exc())
            home.setProperty(LISTS_PROPERTY, 'failed')
            return False

        return True

    def reload_apps(self):
        """ The apps again, after a background refresh of the lists; None on failure """
        try:
            apps = apf_apt.list_apps(apf_apt.device_from_cmdline())
        except Exception:
            log('Failed to read the App Store apps from APT: %s' % traceback.format_exc())
            return None

        self.apf_dict = self.generate_apf_dict(apps)
        self.retrieve_icons()

        return self.apf_dict

    @clog(logger=log, maxlength=10000)
    def generate_apf_dict(self, apps):
        """ id -> APFListItem, in the order apf_apt gives them (by name) """
        apf_dict = {}
        for app in apps:
            app['addon'] = self.addon
            app['icon_path'] = self.icons.cached(app['iconurl'])
            apf_dict[app['id']] = APFListItem().populate(app)

        return apf_dict

    @clog(logger=log)
    def retrieve_icons(self):
        """ Fetch the apps' icons in the background (see apf_icons) """
        thread = threading.Thread(target=self.fetch_icons, args=(list(self.apf_dict.values()),))
        thread.daemon = True
        thread.start()

    def fetch_icons(self, apps):
        # one at a time, also across a reload of the list
        with self.icon_lock:
            for apf in apps:
                if not apf.iconurl:
                    continue
                try:
                    path = self.icons.fetch(apf.iconurl)
                except Exception as e:
                    log('No icon for %s from %s: %s' % (apf.id, apf.iconurl, e))
                    continue
                if path and path != apf.current_icon:
                    apf.set_icon(path)

            self.icons.prune({apf.iconurl for apf in apps if apf.iconurl})

    @staticmethod
    def forget_old_settings():
        """ Earlier versions kept the download.osmc.tv list in hidden settings
            (json_cache, json_lastupdated, install_status_cache). The store has
            no settings now, so delete the file Kodi kept them in. """
        path = os.path.join(ADDON_DATA, 'settings.xml')
        try:
            with open(path, encoding='utf-8') as f:
                if 'json_cache' not in f.read():
                    return
            os.remove(path)
            log('Deleted the old App Store settings')
        except (OSError, ValueError):
            pass

    @clog(logger=log)
    def touch_addon_data_folder(self):
        if not os.path.isdir(ADDON_DATA):
            os.makedirs(ADDON_DATA)

        return ADDON_DATA

    @clog(logger=log)
    def create_apf_store_gui(self, apf_dict):
        xml = "APFBrowser_720OSMC.xml" \
            if xbmcgui.Window(10000).getProperty("SkinHeight") == '720' \
            else "APFBrowser_OSMC.xml"

        return APFGui(xml, self.addon.getAddonInfo('path'), 'Default',
                      apf_dict=apf_dict, addon=self.addon, reload_apps=self.reload_apps)
