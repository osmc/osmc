"""
App Store: is a repository OSMC's own? Shared by the App Store and the app-provenance
APT hook (both in mediacenter-addon-osmc).

A repo counts as official when its cached InRelease (or Release + Release.gpg)
carries a valid signature from one of the keys listed by fingerprint in
OSMC::Apps::Official-Keys. No key file names are assumed: keyrings are found
through APT's own settings (Dir::Etc::Trusted, Dir::Etc::TrustedParts) and the
Signed-By entries in the sources, so the key can move to a keyring package,
be renamed, or be armoured without changing this code.
"""
import base64
import glob
import os
import re
import subprocess
import tempfile

import apt_pkg

DEFAULT_KEYS = ('87356F38CC1553D23E8AE1E1553B25A766C762CC',)  # OSMC repository key (2014)


def official_keys():
    keys = apt_pkg.config.value_list('OSMC::Apps::Official-Keys') or DEFAULT_KEYS
    return {k.replace(' ', '').upper() for k in keys}


def _dearmor(path):
    """ASCII-armoured key -> binary, for gpgv (which apt itself also does)."""
    data, started, in_headers = [], False, False
    with open(path, encoding='ascii', errors='replace') as f:
        for line in f:
            line = line.strip()
            if line.startswith('-----BEGIN'):
                started, in_headers = True, True
                continue
            if line.startswith('-----END'):
                break
            if not started:
                continue
            if in_headers:
                if not line:
                    in_headers = False
                    continue
                if ': ' in line:
                    continue
                in_headers = False
            if line and not line.startswith('='):
                data.append(line)
    return base64.b64decode(''.join(data))


def _keyring_paths():
    found = []
    trusted = apt_pkg.config.find_file('Dir::Etc::Trusted')
    if os.path.isfile(trusted):
        found.append(trusted)
    parts = apt_pkg.config.find_dir('Dir::Etc::TrustedParts')
    found += sorted(p for p in glob.glob(os.path.join(parts, '*'))
                    if p.endswith(('.gpg', '.asc')) and os.path.isfile(p))
    srcs = [apt_pkg.config.find_file('Dir::Etc::sourcelist')]
    sparts = apt_pkg.config.find_dir('Dir::Etc::sourceparts')
    srcs += glob.glob(os.path.join(sparts, '*.list')) + glob.glob(os.path.join(sparts, '*.sources'))
    for src in srcs:
        try:
            text = open(src, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        values = re.findall(r'signed-by=([^\s\]]+)', text, re.I)          # one-line style
        values += re.findall(r'(?im)^Signed-By:\s*(\S+)\s*$', text)         # deb822 style
        for v in values:
            for p in v.split(','):
                if p.startswith('/') and os.path.isfile(p):
                    found.append(p)
    seen, out = set(), []
    for p in found:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


class Signers:
    """Signing-key fingerprints of cached Release files, memoised per file."""

    def __init__(self):
        self._memo = {}
        self._tmp = tempfile.TemporaryDirectory()
        self.keyrings = []
        for p in _keyring_paths():
            if p.endswith('.asc'):
                try:
                    q = os.path.join(self._tmp.name, '%d.gpg' % len(self.keyrings))
                    with open(q, 'wb') as fh:
                        fh.write(_dearmor(p))
                    p = q
                except (OSError, ValueError):
                    continue
            self.keyrings.append(p)

    @staticmethod
    def release_file(pfile):
        """Cached InRelease/Release for a Packages index from the APT cache."""
        cut = pfile.filename.rfind('_%s_binary-' % pfile.component)
        if cut < 0:
            return None
        for cand in (pfile.filename[:cut] + '_InRelease', pfile.filename[:cut] + '_Release'):
            if os.path.exists(cand):
                return cand
        return None

    def fingerprints(self, release):
        """Primary-key fingerprints of every valid signature on a Release file."""
        if release is None:
            return set()
        if release not in self._memo:
            args = [release] if release.endswith('_InRelease') else [release + '.gpg', release]
            cmd = ['gpgv', '--status-fd', '1']
            for k in self.keyrings:
                cmd += ['--keyring', k]
            try:
                out = subprocess.run(cmd + args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     universal_newlines=True).stdout
            except OSError:
                out = ''
            fprs = set()
            for line in out.splitlines():
                f = line.split()
                if len(f) >= 3 and f[1] == 'VALIDSIG':
                    fprs.add((f[11] if len(f) >= 12 else f[2]).upper())   # primary key
            self._memo[release] = fprs
        return self._memo[release]

    def official(self, pfile, keys=None):
        return bool(self.fingerprints(self.release_file(pfile)) & (keys or official_keys()))
