"""iZotope's AU state, every product alike (Neutron 5, its Transient Shaper, Nectar 4, Ozone 11 and
its Imager, and their siblings): the ``data`` blob is a 16-byte header of four u32 LE words — the
product's own word (Neutron 5 and its Transient Shaper ``0x0080fb83``, Nectar 4 ``0x006884fc``,
Ozone 11 and its Imager ``0x00688ade``), a version (1 on Neutron and Nectar, 4 on Ozone, 0 on
some), the length of everything after the third word, and the inflated length — then zlib over a
JSON document of typed values (``{"Type": "Float", "Value": 20.5}``) whose parameters sit under
``DSP State/Value/DSP Elements/Value/<Module>/Value/<Parameter>`` in real units (``neutron-base``,
``neutron-dialled``, and every iZotope state in the owner's sessions).

The module chain is the element ``Element Chain`` (Neutron 5, Nectar 4) or ``ElementChain``
(Ozone 11 and its Imager): its ``Extra Bytes`` is base64 of the module names in order, each behind
a u32 LE length, and on ``ElementChain`` behind one byte more, 0 on every one seen; a fresh
Neutron 5's is the one byte ``0xdb`` and names nothing (``neutron-base``). A module is
switched off by ``<Module>/Bypass`` on Neutron and Ozone and ``<Module>/BYPASS`` on Nectar; a
module has one spelling or the other."""

from __future__ import annotations

import base64
import binascii
import json
import re
import struct
import zlib

NEUTRON = 0x0080FB83
HEADER = 16
_CHAINS = {"Element Chain": 0, "ElementChain": 1}
FRESH = b"\xdb"                                       # a chain no one has reordered
ALIASES = {"Hybrid Dynamic EQ": "Dynamic EQ"}        # Neutron 5's chain name for its EQ element
_BOOKKEEPING = {"Element Name", "Param Version", "Extra Bytes"}
_BAND = re.compile(r"^((?:Aux: )?Band \d+) ")
_ENABLE = re.compile(r"^((?:Aux: )?Band \d+) Enable$")


class IzotopeError(ValueError):
    """Not an iZotope state blob."""


def parse_izotope(blob: bytes) -> dict:
    """The JSON document inside the blob, refused unless the header's lengths agree with the
    blob and what it inflates to, and the document holds ``DSP State``."""
    if len(blob) < HEADER:
        raise IzotopeError("too short for an iZotope state header")
    _product, _version, rest, plain = struct.unpack_from("<IIII", blob, 0)
    if rest != len(blob) - 12:
        raise IzotopeError(f"the header says {rest} bytes follow its third word, the blob has {len(blob) - 12}")
    try:
        raw = zlib.decompress(blob[HEADER:])
    except zlib.error as e:
        raise IzotopeError(f"the state does not inflate: {e}") from None
    if len(raw) != plain:
        raise IzotopeError(f"inflated to {len(raw)} bytes, the header says {plain}")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise IzotopeError(f"the state is not a JSON document: {e}") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("DSP State"), dict):
        raise IzotopeError("the document holds no DSP State")
    return doc


def _elements(doc: dict) -> dict:
    return doc.get("DSP State", {}).get("Value", {}).get("DSP Elements", {}).get("Value", {})


def _scalars(entry: dict) -> dict[str, float | bool | int | str]:
    return {name: node["Value"] for name, node in entry.get("Value", {}).items()
            if isinstance(node, dict) and "Value" in node and not isinstance(node["Value"], (dict, list))}


def dsp_values(doc: dict) -> dict[str, float | bool | int | str]:
    """Every scalar parameter of every DSP element, keyed ``Module/Parameter``."""
    return {f"{module}/{name}": v for module, entry in _elements(doc).items() for name, v in _scalars(entry).items()}


def chain(doc: dict) -> list[str] | None:
    """The module names in the plug-in's order; None when the state keeps no chain, or a fresh
    instance's, which names none."""
    elements = _elements(doc)
    element = next((name for name in _CHAINS if name in elements), None)
    if element is None:
        return None
    extra = _CHAINS[element]
    encoded = elements[element].get("Value", {}).get("Extra Bytes", {}).get("Value")
    try:
        buf = base64.b64decode(encoded or "", validate=True)
    except (binascii.Error, TypeError) as e:
        raise IzotopeError(f"{element}'s names are not base64: {e}") from None
    if buf == FRESH:
        return None
    names, i = [], 0
    while i < len(buf):
        if extra:
            if buf[i] != 0:
                raise IzotopeError(f"{element}: byte {buf[i]} ahead of a name, only 0 is read")
            i += 1
        if i + 4 > len(buf):
            raise IzotopeError(f"{element} ends inside a name's length")
        (n,) = struct.unpack_from("<I", buf, i)
        i += 4
        if i + n > len(buf):
            raise IzotopeError(f"{element} ends inside a name")
        names.append(buf[i:i + n].decode("utf-8"))
        i += n
    return names


def bypassed(values: dict, module: str) -> bool:
    """Whether the module's own switch is off, under either spelling; a module with no switch is
    not bypassed."""
    return bool(values.get(f"{module}/Bypass", values.get(f"{module}/BYPASS", False)))


def pack_izotope(doc: dict, version: int = 1, product: int = NEUTRON) -> bytes:
    """A state blob from the document, laid out as the plug-in lays it out (Neutron 5's word unless
    another product's is given)."""
    raw = json.dumps(doc, indent=3).encode("utf-8")
    packed = zlib.compress(raw)
    return struct.pack("<IIII", product, version, len(packed) + 4, len(raw)) + packed


def band_of(parameter: str) -> str | None:
    """The band a parameter belongs to (``Band 2``, ``Aux: Band 2``), None for a module's own."""
    m = _BAND.match(parameter)
    return m.group(1) if m else None


def element(name: str, doc: dict) -> str:
    """The DSP element a chain name stands for: the element of that name, or the one ``ALIASES``
    gives for a name that differs from its element's."""
    return name if name in _elements(doc) else ALIASES.get(name, name)


def modules(doc: dict) -> list[dict]:
    """Each module of the chain in the plug-in's order (without a chain, each element that holds a
    setting, in the document's order): ``module`` the chain's name, ``on`` (not bypassed) and
    ``values`` its scalars under the state's own names, an EQ's bands that are not enabled and
    the bookkeeping left out."""
    elements, values = _elements(doc), dsp_values(doc)
    order = chain(doc)
    if order is None:
        order = [m for m, entry in elements.items() if set(_scalars(entry)) - _BOOKKEEPING]
    out = []
    for name in order:
        el = element(name, doc)
        own = _scalars(elements.get(el, {}))
        enabled = {m.group(1) for k, v in own.items() if (m := _ENABLE.match(k)) and v is True}
        banded = any(_ENABLE.match(k) for k in own)
        kept = {k: v for k, v in own.items()
                if k not in _BOOKKEEPING and k.lower() != "bypass"
                and not (banded and (b := _BAND.match(k)) and b.group(1) not in enabled)}
        out.append({"module": name, "on": not bypassed(values, el), "values": kept})
    return out
