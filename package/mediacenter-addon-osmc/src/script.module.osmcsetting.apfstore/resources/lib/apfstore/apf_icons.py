# -*- coding: utf-8 -*-
"""
    Copyright (C) 2014-2026 OSMC

    This file is part of script.module.osmcsetting.apfstore

    SPDX-License-Identifier: GPL-2.0-or-later
    See LICENSES/GPL-2.0-or-later for more information.

    App icons, as named by OSMC-App-Icon: https:// URLs only, checked, and kept.

    Icons are kept in the store's add-on data folder, in icons/, each named
    by its SHA-256, with icons.json recording which URL each came from and
    when it was last checked. Icons no app uses any more are deleted.

    On download.osmc.tv the server gives the checksum itself, over HTTPS: the
    URL with ?sha256 appended, never taken from a redirect. The image is
    fetched only when it differs from the copy kept, and it must match.
    download.osmc.tv redirects the download to a mirror, which may be plain
    HTTP: the checksum is what makes that safe. A mirror may be down or out of
    date, so the download is tried a few times; download.osmc.tv picks a
    mirror each time.

    Elsewhere HTTPS is the only check, so every hop must be HTTPS: an http://
    redirect is followed as https://. An icon is checked again after a day.
"""

import hashlib
import json
import os
import re
import threading
import time

from urllib.parse import urljoin
from urllib.parse import urlsplit

import requests

OSMC_HOST = 'download.osmc.tv'
OSMC_TRIES = 4
CHECK_AGAIN_AFTER = 24 * 60 * 60
MAX_BYTES = 1024 * 1024
MAX_REDIRECTS = 5
TIMEOUT = 20
EXTENSIONS = ('.png', '.jpg', '.jpeg')


class IconError(Exception):
    pass


def download(url, follow_redirects=True, http_redirects=False):
    """ The body of a GET of an https:// URL. Redirects are followed by hand.

        With http_redirects, a redirect may lead to an http:// URL: only for
        download.osmc.tv, whose checksum is checked separately. Otherwise every
        hop must be HTTPS, and an http:// redirect is followed as https://. """
    first = True
    for _ in range(MAX_REDIRECTS + 1):
        scheme = urlsplit(url).scheme
        if scheme != 'https' and not (http_redirects and not first and scheme == 'http'):
            raise IconError('not https: %s' % url)

        response = requests.get(url, allow_redirects=False, timeout=TIMEOUT, stream=True)
        try:
            if response.status_code in (301, 302, 303, 307, 308):
                if not follow_redirects:
                    raise IconError('unexpected redirect from %s' % url)
                url = urljoin(url, response.headers.get('Location', ''))
                if url.startswith('http://') and not http_redirects:
                    url = 'https://' + url[len('http://'):]
                first = False
                continue

            response.raise_for_status()
            data = response.raw.read(MAX_BYTES + 1, decode_content=True)
            if len(data) > MAX_BYTES:
                raise IconError('larger than %d bytes: %s' % (MAX_BYTES, url))
            return data

        finally:
            response.close()

    raise IconError('too many redirects: %s' % url)


def osmc_checksum(url):
    """ The SHA-256 download.osmc.tv gives for a file it serves """
    answer = download(url + '?sha256', follow_redirects=False).decode('ascii', 'replace')
    checksum = answer.split()[0].lower() if answer.split() else ''
    if not re.match(r'^[0-9a-f]{64}$', checksum):
        raise IconError('no checksum for %s' % url)
    return checksum


class IconCache(object):

    def __init__(self, folder):
        self.folder = folder
        self.index_file = os.path.join(folder, 'icons.json')
        self.lock = threading.Lock()

        try:
            os.makedirs(folder)
        except OSError:
            pass

        try:
            with open(self.index_file, encoding='utf-8') as f:
                self.index = json.load(f)
        except (OSError, ValueError):
            self.index = {}

    def cached(self, url):
        """ The icon kept for url, or None """
        entry = self.index.get(url or '')
        if not entry:
            return None
        path = os.path.join(self.folder, entry['file'])
        return path if os.path.isfile(path) else None

    def fetch(self, url):
        """ The icon for url, fetched or checked again if it is due; None if url
            is not an https:// URL. Raises IconError, or a requests exception,
            if the icon cannot be fetched or does not match its checksum. """
        parts = urlsplit(url or '')
        if parts.scheme != 'https' or not parts.hostname:
            return None

        now = time.time()
        kept = self.cached(url)
        if kept and now - self.index[url].get('checked', 0) < CHECK_AGAIN_AFTER:
            return kept

        extension = os.path.splitext(parts.path)[1].lower()
        if extension not in EXTENSIONS:
            extension = '.png'

        if parts.hostname == OSMC_HOST:
            checksum = osmc_checksum(url)
            if kept and self.index[url]['file'] == checksum + extension:
                self.remember(url, self.index[url]['file'], now)
                return kept

            data = None
            for _ in range(OSMC_TRIES):
                try:
                    data = download(url, http_redirects=True)
                except (IconError, requests.RequestException) as e:
                    error = e
                    continue
                if hashlib.sha256(data).hexdigest() == checksum:
                    break
                error = IconError('does not match the checksum %s gives: %s' % (OSMC_HOST, url))
                data = None

            if data is None:
                raise error

        else:
            data = download(url)
            checksum = hashlib.sha256(data).hexdigest()

        name = checksum + extension
        path = os.path.join(self.folder, name)
        with open(path + '.tmp', 'wb') as f:
            f.write(data)
        os.replace(path + '.tmp', path)

        self.remember(url, name, now)
        return path

    def remember(self, url, name, checked):
        with self.lock:
            self.index[url] = {'file': name, 'checked': checked}
            self.save()

    def prune(self, urls_in_use):
        """ Forget the icons no app uses any more, and delete their files """
        with self.lock:
            self.index = {url: entry for url, entry in self.index.items() if url in urls_in_use}
            self.save()
            files = {entry['file'] for entry in self.index.values()}

        for name in os.listdir(self.folder):
            if name != 'icons.json' and name not in files:
                try:
                    os.remove(os.path.join(self.folder, name))
                except OSError:
                    pass

    def save(self):
        with open(self.index_file + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(self.index, f)
        os.replace(self.index_file + '.tmp', self.index_file)
