"""Match KeePass entry URLs to a browser tab hostname.

Host search ignores scheme, port, path, and query. An entry URL with no
scheme (``example.com`` or ``example.com/login``) still yields a hostname.
Matching is by registrable domain: ``accounts.example.com`` matches an entry
stored as ``example.com``, and the reverse. IP addresses and single-label
hosts such as ``localhost`` match only exactly.
"""

from ipaddress import ip_address
from urllib.parse import urlparse

# Multi-label public suffixes. Not the full Public Suffix List; enough that
# two sites under a shared suffix such as ``co.uk`` or ``github.io`` do not
# match each other. Unknown suffixes fall back to the last two labels.
_MULTI_SUFFIXES = frozenset({
    'ac.uk', 'co.uk', 'gov.uk', 'ltd.uk', 'me.uk', 'net.uk', 'org.uk',
    'plc.uk', 'sch.uk',
    'com.au', 'net.au', 'org.au', 'edu.au', 'gov.au', 'asn.au', 'id.au',
    'co.nz', 'net.nz', 'org.nz', 'govt.nz', 'ac.nz',
    'co.jp', 'or.jp', 'ne.jp', 'ac.jp', 'go.jp', 'ad.jp', 'ed.jp', 'gr.jp',
    'com.br', 'net.br', 'org.br', 'gov.br',
    'co.za', 'org.za', 'web.za', 'gov.za',
    'com.cn', 'net.cn', 'org.cn', 'gov.cn',
    'co.in', 'net.in', 'org.in', 'firm.in', 'gen.in', 'ind.in',
    'com.mx', 'org.mx', 'gob.mx',
    'co.kr', 'or.kr', 'ne.kr', 'go.kr',
    'com.tw', 'org.tw', 'idv.tw',
    'com.sg', 'edu.sg', 'gov.sg',
    'com.hk', 'org.hk', 'gov.hk',
    'co.il', 'org.il', 'ac.il',
    'com.tr', 'org.tr', 'gov.tr',
    'co.id', 'or.id', 'web.id',
    'com.ar', 'org.ar',
    'github.io', 'herokuapp.com', 'appspot.com', 'azurewebsites.net',
    'cloudfront.net', 'pages.dev', 'web.app', 'firebaseapp.com',
    'blogspot.com', 'wordpress.com', 's3.amazonaws.com',
})


def _valid_hostname(host):
    if not host or len(host) > 253:
        return False
    try:
        ip_address(host)
        return True
    except ValueError:
        pass
    labels = host.split('.')
    for label in labels:
        if not label or len(label) > 63:
            return False
        if label.startswith('-') or label.endswith('-'):
            return False
        for char in label:
            if not (char.isalnum() or char in '-_'):
                return False
    return True


def _idna_host(host):
    host = host.strip().rstrip('.').lower()
    if not host:
        return None
    if host.startswith('[') and host.endswith(']'):
        host = host[1:-1]
    try:
        ip_address(host)
        return host
    except ValueError:
        pass
    try:
        host = host.encode('idna').decode('ascii')
    except (UnicodeError, UnicodeDecodeError):
        return None
    if not _valid_hostname(host):
        return None
    return host


def _parseable_url(value):
    """Return a URL ``urlparse`` can read a hostname from.

    KeePass URL fields often omit the scheme. ``urlparse('example.com')``
    treats that as a path, so a scheme is added before parsing.
    """
    text = str(value).strip()
    if not text:
        return None
    if '://' in text:
        return text
    if text.startswith('//'):
        return 'https:' + text
    return 'https://' + text


def hostname_from_url(value):
    """Return the hostname of a URL or bare host, or ``None``."""
    if value is None:
        return None
    candidate = _parseable_url(value)
    if candidate is None:
        return None
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return None
    host = parsed.hostname
    if not host:
        return None
    return _idna_host(host)


def normalize_host(value):
    """Normalize a query host or URL to a hostname, or ``None`` if invalid."""
    return hostname_from_url(value)


def _is_ip_or_single_label(host):
    try:
        ip_address(host)
        return True
    except ValueError:
        pass
    return '.' not in host


def registrable_domain(host):
    """Return the registrable domain for ``host``, or ``host`` itself."""
    if not host:
        return None
    host = host.lower().rstrip('.')
    if _is_ip_or_single_label(host):
        return host
    labels = host.split('.')
    for index in range(len(labels)):
        suffix = '.'.join(labels[index:])
        if suffix in _MULTI_SUFFIXES:
            if index == 0:
                return host
            return '.'.join(labels[index - 1:])
    if len(labels) >= 2:
        return '.'.join(labels[-2:])
    return host


def hosts_match(page_host, entry_host):
    """Return whether two hostnames should be treated as the same site."""
    if not page_host or not entry_host:
        return False
    page_host = page_host.lower().rstrip('.')
    entry_host = entry_host.lower().rstrip('.')
    if page_host == entry_host:
        return True
    if _is_ip_or_single_label(page_host) or _is_ip_or_single_label(entry_host):
        return False
    page_reg = registrable_domain(page_host)
    entry_reg = registrable_domain(entry_host)
    return bool(page_reg) and page_reg == entry_reg


def entry_matches_host(entry_url, page_host):
    """Return whether a KeePass URL field matches ``page_host``."""
    entry_host = hostname_from_url(entry_url)
    return hosts_match(page_host, entry_host)
