# -*- coding: utf-8 -*-
"""
    Copyright (C) 2014-2026 OSMC

    This file is part of script.module.osmcsetting.apfstore

    SPDX-License-Identifier: GPL-2.0-or-later
    See LICENSES/GPL-2.0-or-later for more information.

    The App Store's list of apps, read from APT.

    Each app is a package whose control file carries the OSMC-App-* fields
    (see package/mediacenter-addon-osmc/app-store-control.example). They reach
    the device in the repository's package lists, so the store reads what APT
    already has: no root, no lock, no network. Kodi is not needed either, so
    this module can be tested on its own.
"""

import datetime
import json
import os
import re
import sys

import apt_pkg

# Shared with the app-provenance APT hook, which mediacenter-addon-osmc
# installs in /usr/lib/osmc
OSMC_LIB = '/usr/lib/osmc'
if OSMC_LIB not in sys.path:
    sys.path.append(OSMC_LIB)

import app_store_official_repos as official_repos  # noqa: E402

SCHEMA = 1                                         # highest OSMC-App value understood
PROVENANCE = '/var/lib/osmc/app-provenance'        # written by the app-provenance hook
LISTS_STAMP = '/var/lib/osmc/apt-lists-updated'    # touched after each successful apt update


def device_from_cmdline(path='/proc/cmdline'):
    """ The osmcdev= value from the kernel command line, e.g. vero5, or None """
    try:
        with open(path, encoding='utf-8') as f:
            for token in f.read().split():
                if token.startswith('osmcdev='):
                    return token[len('osmcdev='):]
    except OSError:
        pass
    return None


def lists_updated():
    """ When the package lists were last updated successfully, as a Unix time,
        or None if that has not been recorded yet """
    try:
        return os.stat(LISTS_STAMP).st_mtime
    except OSError:
        return None


def debian_description(long_desc):
    """ An extended Description as display text (Debian Policy 5.6.13).

        Wrapped lines are joined into paragraphs, so Kodi's textbox wraps them to
        its own width; a " ." line separates paragraphs; a line starting with two
        spaces is kept exactly as written.
    """
    out, para = [], []

    def flush():
        if para:
            out.append(' '.join(para))
            del para[:]

    for line in long_desc.split('\n')[1:]:       # line 0 is the synopsis
        line = line[1:] if line.startswith(' ') else line
        if line.strip() == '.':
            flush()
            out.append('')
        elif line.startswith(' '):
            flush()
            out.append(line)
        else:
            para.append(line.strip())
    flush()
    return '\n'.join(out).strip('\n')


def installed_official(name, ver):
    """ Was the installed version from an official repository when it was installed?

        True or False from the app-provenance record. None when there is no record
        for this exact version: installed before the hook reached the device, in
        the same upgrade that brought it, or with dpkg -i.
    """
    try:
        with open(os.path.join(PROVENANCE, '%s_%s.json' % (name, ver.arch)),
                  encoding='utf-8') as f:
            record = json.load(f)
    except (OSError, ValueError):
        return None

    if record.get('version') != ver.ver_str:
        return None
    return bool(record.get('official'))


def _repo_file(ver):
    """ First (package file, index) of a version that comes from a repository,
        rather than from dpkg's status file """
    for pfile, index in ver.file_list:
        if pfile.archive != 'now' and not pfile.not_source:
            return pfile, index
    return None, None


def list_apps(device, today=None, skip_origins=('Debian',)):
    """ Every App Store app APT knows of for this device, sorted by name.

        Each is a dict with the keys the store has always used (id, name,
        shortdesc, longdesc, maintained-by, version, lastupdated, iconurl), plus:

          status              installable, installed, update_available, or
                              not_in_repo (installed, but no repository has it now)
          installed_version   or None
          official            the repository offering it is signed by an OSMC key
          installed_official  see installed_official(); None if not installed
          repo_site           host of the repository offering it, or None
          expires             OSMC-App-Expires, or None
    """
    apt_pkg.init()
    today = today or datetime.date.today().isoformat()
    cache = apt_pkg.Cache(None)                  # None: no progress output
    depcache = apt_pkg.DepCache(cache)           # applies /etc/apt/preferences
    records = apt_pkg.PackageRecords(cache)
    sources = apt_pkg.SourceList()
    sources.read_main_list()
    signers = official_repos.Signers()
    keys = official_repos.official_keys()

    native = apt_pkg.config.find('APT::Architecture')
    # Debian's own package lists never hold apps; not reading their records
    # saves tens of thousands of lookups. A repository that falsely claims to
    # be Debian only hides its own apps.
    scan = {pf.id for pf in cache.file_list
            if pf.archive != 'now' and not pf.not_source and pf.origin not in skip_origins}

    apps = []
    for pkg in cache.packages:
        ver = depcache.get_candidate_ver(pkg)
        if ver is None or ver.arch not in (native, 'all'):
            continue                             # also hides foreign-architecture builds

        pfile, index = _repo_file(ver)
        in_repo = pfile is not None
        if not in_repo:
            if pkg.current_ver is None:
                continue
            pfile, index = ver.file_list[0]      # installed, gone from every repository
        elif pfile.id not in scan:
            continue

        records.lookup((pfile, index))
        section = apt_pkg.TagSection(records.record)
        try:
            if not 0 < int(section.get('OSMC-App', '0')) <= SCHEMA:
                continue
        except ValueError:
            continue

        devices = section.get('OSMC-App-Devices', '').split()
        if devices and device not in devices:
            continue

        current = pkg.current_ver
        expires = section.get('OSMC-App-Expires', '')
        if expires and expires < today and current is None:
            continue                             # past its expiry: no new installs

        if not in_repo:
            status = 'not_in_repo'
        elif current is None:
            status = 'installable'
        elif current.id == ver.id:
            status = 'installed'
        else:
            status = 'update_available'

        description = ver.translated_description
        records.lookup(description.file_list[0])
        shortdesc = records.short_desc
        longdesc = debian_description(records.long_desc)

        source_index = sources.find_index(pfile) if in_repo else None
        trusted = bool(source_index and source_index.is_trusted)

        apps.append({
            'id': pkg.name,
            'name': section.get('OSMC-App-Name', pkg.name),
            'shortdesc': shortdesc,
            'longdesc': longdesc,
            'maintained-by': section.get('OSMC-App-Maintained-By') or
                             re.sub(r'\s*<[^>]*>', '', section.get('Maintainer', '')),
            'version': ver.ver_str,
            'lastupdated': section.get('OSMC-App-Updated', ''),
            'iconurl': section.get('OSMC-App-Icon', ''),
            'status': status,
            'installed_version': current.ver_str if current else None,
            'official': in_repo and trusted and signers.official(pfile, keys),
            'installed_official': installed_official(pkg.name, current) if current else None,
            'repo_site': pfile.site if in_repo else None,
            'expires': expires or None,
        })

    return sorted(apps, key=lambda app: app['name'].lower())
