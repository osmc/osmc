"""
App Store: is a repository OSMC's own? Shared by the App Store and the app-provenance
APT hook (both in mediacenter-addon-osmc).

A repo counts as official when its cached InRelease (or Release + Release.gpg)
carries a valid signature from one of the keys listed by fingerprint in
OSMC::Apps::Official-Keys. Any one listed key is enough, so a repository can be
signed with an old and a new key while devices move from one to the other.

Signatures are checked with the tool APT itself uses on the system: sqv where
APT verifies with sqv (Debian 13 "trixie" on), with APT's crypto policy, and
gpgv otherwise (Bullseye). A signature APT would reject is rejected here too.

No key file names are assumed: keyrings are found through APT's own settings
(Dir::Etc::Trusted, Dir::Etc::TrustedParts) and the Signed-By entries in the
sources, including a key written inline in a .sources file, so the key can move
to a keyring package, be renamed, or be armoured without changing this code.
"""
import base64
import glob
import os
import re
import subprocess
import tempfile

import apt_pkg

DEFAULT_KEYS = (
    '87356F38CC1553D23E8AE1E1553B25A766C762CC',  # 2014 key: Buster and Bullseye suites
    'AE502AF5179875F7B121B0253ACCB553B83EB02A',  # OSMC repository 031226: Trixie on
)

SQV = '/usr/bin/sqv'  # where APT runs it from
# Where APT's sqv method looks for its crypto policy, in order (apt methods/sqv.cc):
# names are environment variables, paths are files.
SQV_POLICIES = (
    'APT_SEQUOIA_CRYPTO_POLICY',
    '/etc/crypto-policies/back-ends/apt-sequoia.config',
    '/var/lib/crypto-config/profiles/current/apt-sequoia.config',
    'SEQUOIA_CRYPTO_POLICY',
    '/etc/crypto-policies/back-ends/sequoia.config',
    '/var/lib/crypto-config/profiles/current/sequoia.config',
    '/usr/share/apt/default-sequoia.config',
)
KEY_BLOCK = '-----BEGIN PGP PUBLIC KEY BLOCK-----'
FINGERPRINT = re.compile(r'^(?:[0-9A-F]{40}|[0-9A-F]{64})$')  # OpenPGP v4 and v6 keys


def official_keys():
    keys = apt_pkg.config.value_list('OSMC::Apps::Official-Keys') or DEFAULT_KEYS
    return {k.replace(' ', '').upper() for k in keys}


def apt_uses_sqv():
    """True where APT checks signatures with sqv (apt-pkg/acquire-item.cc): this APT
    has an sqv method, sqv is installed and APT::Key::GPGVCommand is not set.
    Always False on Bullseye, whose APT only has gpgv."""
    methods = apt_pkg.config.find_dir('Dir::Bin::Methods')
    return (os.path.isfile(os.path.join(methods, 'sqv')) and os.access(SQV, os.X_OK)
            and not apt_pkg.config.find('APT::Key::GPGVCommand'))


def sqv_policy():
    """The crypto policy file APT's sqv method would use, or None for sqv's own."""
    for name in SQV_POLICIES:
        if '/' in name:
            if os.path.exists(name):
                return name
        elif name in os.environ:
            return os.environ[name] or None
    return None


def _dearmor(text):
    """ASCII-armoured key -> binary, for gpgv (which apt itself also does)."""
    data, started, in_headers = [], False, False
    for line in text.splitlines():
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


def _usable(data):
    """APT's own test for a keyring file: an armoured public key block, or binary
    data starting with a public key packet. Empty and other files are skipped, as
    APT skips them."""
    if KEY_BLOCK.encode() in data:
        return b'-----END' in data
    return bool(data) and data[0] in (0x98, 0x99, 0xC6)


def _signed_by(text):
    """Signed-By values in a sources file: one-line [signed-by=...] options, and
    deb822 Signed-By fields, including a key written inline over several lines."""
    values = re.findall(r'signed-by=([^\s\]]+)', text, re.I)
    field = None
    for line in text.splitlines() + ['']:
        if field is not None and line[:1] in (' ', '\t') and line.strip():
            field.append('' if line.strip() == '.' else line.strip())
            continue
        if field is not None:
            values.append('\n'.join(field).strip())
            field = None
        m = re.match(r'(?i)signed-by:(.*)$', line)
        if m:
            field = [m.group(1).strip()]
    return values


def _keyrings(tmpdir):
    """(path, contents) of each usable keyring APT may check a signature against:
    Dir::Etc::Trusted, Dir::Etc::TrustedParts, and every Signed-By in the sources.
    Keys written inline in a .sources file are saved to tmpdir."""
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
        for value in _signed_by(text):
            if KEY_BLOCK in value:
                path = os.path.join(tmpdir, 'inline-%d.asc' % len(found))
                with open(path, 'w', encoding='ascii', errors='replace') as fh:
                    fh.write(value + '\n')
                found.append(path)
                continue
            found += [p for p in re.split(r'[,\s]+', value) if p.startswith('/') and os.path.isfile(p)]
    out, seen = [], set()
    for p in found:
        if p in seen:
            continue
        seen.add(p)
        try:
            with open(p, 'rb') as fh:
                data = fh.read()
        except OSError:
            continue
        if _usable(data):
            out.append((p, data))
    return out


class Signers:
    """Signing-key fingerprints of cached Release files, memoised per file."""

    def __init__(self):
        self._memo = {}
        self._tmp = tempfile.TemporaryDirectory()
        self.sqv = apt_uses_sqv()
        self.keyrings = []
        for p, data in _keyrings(self._tmp.name):
            if not self.sqv and KEY_BLOCK.encode() in data:  # gpgv only reads binary keyrings
                try:
                    q = os.path.join(self._tmp.name, '%d.gpg' % len(self.keyrings))
                    with open(q, 'wb') as fh:
                        fh.write(_dearmor(data.decode('ascii', errors='replace')))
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
        if release is None or not self.keyrings:
            return set()
        if release not in self._memo:
            self._memo[release] = self._sqv(release) if self.sqv else self._gpgv(release)
        return self._memo[release]

    def _gpgv(self, release):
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
        return fprs

    def _sqv(self, release):
        """sqv prints the primary-key fingerprint of each valid signature, one per line."""
        env = dict(os.environ)
        policy = sqv_policy()
        if policy:
            env['SEQUOIA_CRYPTO_POLICY'] = policy
        output = os.path.join(self._tmp.name, 'message')
        while self.keyrings:
            cmd = [SQV]
            for k in self.keyrings:
                cmd += ['--keyring', k]
            if release.endswith('_InRelease'):
                cmd += ['--cleartext', '--output', output, release]
            else:
                cmd += ['--signature-file', release + '.gpg', release]
            try:
                r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   universal_newlines=True, env=env)
            except OSError:
                return set()
            finally:
                if os.path.exists(output):
                    os.unlink(output)
            # sqv stops at a keyring it can't read ("Failed to parse keyring",
            # "Malformed certificate in keyring", ...). APT only gives it the
            # keyrings of the source being checked; this gives it every keyring,
            # so drop the unreadable one and try again rather than lose the others.
            bad = re.search(r'keyring "([^"]+)"', r.stderr)
            if r.returncode != 0 and bad and bad.group(1) in self.keyrings:
                self.keyrings.remove(bad.group(1))
                continue
            return {line.strip().upper() for line in r.stdout.splitlines()
                    if FINGERPRINT.match(line.strip().upper())}
        return set()

    def official(self, pfile, keys=None):
        return bool(self.fingerprints(self.release_file(pfile)) & (keys or official_keys()))
