# -*- coding: utf-8 -*-
"""
    Copyright (C) 2014-2020 OSMC (KodeKarnage)

    This file is part of script.module.osmcsetting.apfstore

    SPDX-License-Identifier: GPL-2.0-or-later
    See LICENSES/GPL-2.0-or-later for more information.
"""

import os
import shutil
import subprocess
import threading
import traceback
from io import open

import requests

import xbmcaddon
import xbmcgui
import xbmcvfs
from osmccommon.osmc_language import LangRetriever
from osmccommon.osmc_logging import StandardLogger
from osmccommon.osmc_logging import clog

from . import apf_apt
from .apf_class import APFListItem
from .apf_gui import APFGui

try:
    import queue as Queue
except ImportError:
    import Queue

ADDON_ID = "script.module.osmcsetting.apfstore"
ADDON_DATA = xbmcvfs.translatePath('special://userdata/addon_data/%s/' % ADDON_ID)

log = StandardLogger(ADDON_ID, os.path.basename(__file__)).log


class APFStore(object):
    """ The App Store: lists the apps APT knows of (see apf_apt), and hands
        installs and removals to the update service """

    def __init__(self, addon=None):

        self._addon = addon
        self._lang = None

        # do not proceed if the version is alpha
        if self.check_for_unsupported_version() == 'alpha':
            return

        self.touch_addon_data_folder()

        try:
            apps = apf_apt.list_apps(apf_apt.device_from_cmdline())
        except Exception:
            log('Failed to read the App Store apps from APT: %s' % traceback.format_exc())
            return

        self.apf_dict = self.generate_apf_dict(apps)

        self.apf_gui = self.create_apf_store_gui(self.apf_dict)

        self.retrieve_icons()

        self.apf_gui.doModal()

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

    @clog(logger=log, maxlength=10000)
    def generate_apf_dict(self, apps):
        """ id -> APFListItem, in the order apf_apt gives them (by name) """
        apf_dict = {}
        for app in apps:
            app['addon'] = self.addon
            apf_dict[app['id']] = APFListItem().populate(app)

        return apf_dict

    @clog(logger=log)
    def retrieve_icons(self):

        thread_queue = Queue.Queue()

        for ident, apf in self.apf_dict.items():

            if apf.retrieve_icon:
                thread_queue.put(apf)

        t = threading.Thread(target=self.grab_icon_from_sam, args=(thread_queue,))
        t.daemon = True
        t.start()

    @clog(logger=log)
    def grab_icon_from_sam(self, thread_queue):

        while True:

            try:
                # grabs the item from the queue
                # the get BLOCKS and waits 1 second before throwing a Queue Empty error
                q_item = thread_queue.get(True, 1)

                thread_queue.task_done()

                # download the icon and save it in ADDON_DATA
                response = requests.get(q_item.iconurl, stream=True)

                icon_name = q_item.iconurl.split('/')[-1]

                with open(os.path.join(ADDON_DATA, icon_name), 'wb') as out_file:
                    shutil.copyfileobj(response.raw, out_file)

                del response

                q_item.refresh_icon()

            except Queue.Empty:
                log('Queue.Empty error')
                break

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
                      apf_dict=apf_dict, addon=self.addon)
