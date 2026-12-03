# -*- coding: utf-8 -*-
"""
    Copyright (C) 2014-2020 OSMC (KodeKarnage)

    This file is part of script.module.osmcsetting.apfstore

    SPDX-License-Identifier: GPL-2.0-or-later
    See LICENSES/GPL-2.0-or-later for more information.
"""

import os

import xbmcaddon
import xbmcgui
import xbmcvfs
from osmccommon.osmc_language import LangRetriever
from osmccommon.osmc_logging import StandardLogger

ADDON_ID = "script.module.osmcsetting.apfstore"
ADDON_DATA = xbmcvfs.translatePath('special://userdata/addon_data/%s/' % ADDON_ID)

log = StandardLogger(ADDON_ID, os.path.basename(__file__)).log


class APFListItem(xbmcgui.ListItem):
    """ One app in the App Store, filled from a dict as apf_apt.list_apps() gives it """

    def __init__(self):
        super(APFListItem, self).__init__(offscreen=True)

        self._addon = None
        self._lang = None
        self._skin_media_folder = None

        self.id = 'none'
        self.name = 'none'
        self.shortdesc = ''
        self.longdesc = ''
        self.maintainedby = ''
        self.version = ''
        self.lastupdated = ''
        self.iconurl = ''
        self.current_icon = ''

        self.installed = False
        self.status = 'installable'
        self.official = False
        self.installed_official = None
        self.repo_site = ''

    def populate(self, data):
        self.id = data.get('id', 'none')
        self.name = data.get('name', 'none')
        self.shortdesc = data.get('shortdesc', '')
        self.longdesc = data.get('longdesc', '')
        self.maintainedby = data.get('maintained-by', '')
        self.version = data.get('version', '')
        self.lastupdated = data.get('lastupdated', '')
        self._addon = data.get('addon', None)

        # the store fetches icons in the background; meanwhile show the copy
        # kept from last time, or the OSMC logo
        self.iconurl = data.get('iconurl', '')
        self.current_icon = data.get('icon_path') or \
            os.path.join(self.skin_media_folder, 'osmc_logo.png')

        self.installed = False
        self.status = data.get('status', 'installable')
        self.official = data.get('official', False)
        self.installed_official = data.get('installed_official')
        self.repo_site = data.get('repo_site') or ''

        self.setLabel(self.name)
        self.setProperty('Addon.Description', self.longdesc)
        self.setProperty('Addon.Creator', self.maintainedby)
        self.setProperty('Addon.Name', self.name)
        self.setProperty('Addon.Version', self.version)
        self.setArt({
            'icon': self.current_icon
        })

        # installed, with or without an update waiting, or gone from every repository
        if self.status != 'installable':
            self.set_installed(True)

        # before it is installed, warn about an app from a repository that is
        # not signed by an OSMC key
        elif not self.official:
            self.setLabel2(self.lang(32031))

        return self

    @property
    def addon(self):
        if not self._addon:
            self._addon = xbmcaddon.Addon(ADDON_ID)
        return self._addon

    @property
    def skin_media_folder(self):
        if not self._skin_media_folder:
            self._skin_media_folder = os.path.join(self.addon.getAddonInfo('path'),
                                                   'resources', 'skins', 'Default', 'media')
        return self._skin_media_folder

    def lang(self, value):
        if not self._lang:
            retriever = LangRetriever(self.addon)
            self._lang = retriever.lang
        return self._lang(value)

    def source(self):
        """ Where the app comes from, for its info page.

            Installed: where the installed version came from, as the app-provenance
            hook recorded it; "Unverified" if there is no record (installed before
            the hook reached the device, in the same upgrade that brought it, or
            with dpkg -i). Not installed: the repository offering it.
        """
        if self.installed:
            if self.installed_official is True:
                return self.lang(32028)
            if self.installed_official is False:
                return self.lang(32029)
            return self.lang(32030)

        if self.official:
            return self.lang(32026)
        if self.repo_site:
            return self.lang(32027) % self.repo_site
        return self.lang(32031)

    def set_installed(self, status):
        if status is True:
            self.installed = True
            self.setLabel2(self.lang(32005))

    def set_icon(self, path):
        """ Show the icon at path: one apf_icons has fetched and checked """
        self.current_icon = path
        self.setArt({
            'icon': self.current_icon
        })
