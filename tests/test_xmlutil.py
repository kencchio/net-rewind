from netrewind.xmlutil import NATIVE_NS, canonical, parse, wrap_config


def test_canonical_ignores_whitespace_and_prefixes():
    a = parse('<native xmlns="{}"><hostname>R1</hostname></native>'.format(NATIVE_NS))
    b = parse('<x:native xmlns:x="{}">\n  <x:hostname>R1</x:hostname>\n</x:native>'
              .format(NATIVE_NS))
    assert canonical(a) == canonical(b)


def test_canonical_detects_value_change():
    a = parse('<native xmlns="{}"><hostname>R1</hostname></native>'.format(NATIVE_NS))
    b = parse('<native xmlns="{}"><hostname>R2</hostname></native>'.format(NATIVE_NS))
    assert canonical(a) != canonical(b)


def test_canonical_of_none_is_none():
    assert canonical(None) is None


def test_wrap_config_uses_netconf_namespace():
    native = parse('<native xmlns="{}"/>'.format(NATIVE_NS))
    xml = wrap_config(native)
    assert xml.startswith('<config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">')
