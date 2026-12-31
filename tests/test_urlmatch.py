from pywebpass.urlmatch import (
    entry_matches_host,
    hostname_from_url,
    hosts_match,
    normalize_host,
    registrable_domain,
)


def test_hostname_from_url_ignores_scheme_port_and_path():
    assert hostname_from_url('https://Accounts.Example.COM:8443/login?next=/') == 'accounts.example.com'
    assert hostname_from_url('http://example.com/path') == 'example.com'
    assert hostname_from_url('example.com') == 'example.com'
    assert hostname_from_url('example.com/login') == 'example.com'
    assert hostname_from_url('example.com:8443/login') == 'example.com'
    assert hostname_from_url('//cdn.example.com/app') == 'cdn.example.com'
    assert hostname_from_url('') is None
    assert hostname_from_url(None) is None
    assert hostname_from_url('   ') is None


def test_normalize_host_accepts_host_or_url():
    assert normalize_host('accounts.example.com') == 'accounts.example.com'
    assert normalize_host('https://accounts.example.com/signin') == 'accounts.example.com'
    assert normalize_host('not a host') is None


def test_registrable_domain_and_site_match():
    assert registrable_domain('accounts.example.com') == 'example.com'
    assert registrable_domain('example.com') == 'example.com'
    assert registrable_domain('foo.bar.co.uk') == 'bar.co.uk'
    assert registrable_domain('localhost') == 'localhost'
    assert registrable_domain('127.0.0.1') == '127.0.0.1'

    assert hosts_match('accounts.example.com', 'example.com')
    assert hosts_match('example.com', 'login.example.com')
    assert hosts_match('www.example.com', 'example.com')
    assert hosts_match('mail.example.com', 'accounts.example.com')
    assert not hosts_match('example.com', 'example.org')
    assert not hosts_match('example.com.evil.com', 'example.com')
    assert not hosts_match('notexample.com', 'example.com')
    assert not hosts_match('foo.co.uk', 'bar.co.uk')
    assert hosts_match('a.foo.co.uk', 'foo.co.uk')
    assert hosts_match('localhost', 'localhost')
    assert not hosts_match('localhost', 'example.com')
    assert hosts_match('127.0.0.1', '127.0.0.1')
    assert not hosts_match('127.0.0.1', '127.0.0.2')


def test_entry_url_without_scheme_matches_page_host():
    assert entry_matches_host('example.com/login', 'accounts.example.com')
    assert entry_matches_host('https://login.example.com', 'example.com')
    assert not entry_matches_host('', 'example.com')
    assert not entry_matches_host('https://other.test', 'example.com')
