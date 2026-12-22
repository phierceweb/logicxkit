"""IK T-RackS 5 state. The Suite keeps its module chain in a JUCE ValueTree
``Chain`` prop (binary var) holding a plain ``<Session>`` XML document:
per-snapshot ``<Slot>`` groups whose ``<SlotN>`` children carry the module
GUID, bypass flag, and every module parameter as named attributes. The AU
itself exposes only 16 shallow params, so this is the real read path. A
single-module plug-in (TR5 Stealth Limiter) keeps the ``<Session>`` itself as
``jucePluginState`` (`decode_tr5_module`).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from logicxkit.au.services.juce import decode_juce_xml, parse_value_tree


def decode_tr5(state: bytes) -> dict | None:
    tree = parse_value_tree(state)
    if tree is None or tree.get("type") != "State":
        return None
    chain = tree["props"].get("Chain")
    if not isinstance(chain, bytes):
        return None
    xml_text = decode_juce_xml(chain) or chain.rstrip(b"\x00").decode("utf-8", "replace")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    if root.tag != "Session":
        return None
    snapshots = []
    for snap in root.findall("Slot"):
        slots = []
        for el in snap:
            if el.tag == "SlotMasterMatch" or not el.tag.startswith("Slot"):
                continue
            module = el.find("Module")
            slots.append({"slot": el.tag, "bypass": el.get("Bypass"),
                          "guid": el.get("ChainNodeModuleGUID"),
                          "params": dict(module.attrib) if module is not None else {}})
        snapshots.append({"snapshot": snap.get("SnapshotID"),
                          "preset": snap.get("PresetPath"), "slots": slots})
    return {"current_preset": root.get("CurrentPreset"), "snapshots": snapshots}


def decode_tr5_module(state: bytes) -> dict | None:
    """A single-module T-RackS plug-in's state (TR5 Stealth Limiter): ``jucePluginState`` is plain XML,
    ``<Session CurrentPreset CurrentSnapshot>`` holding one ``<Slot Bypass Model SnapshotID>`` per
    snapshot (four), each with one ``<Module>`` whose attributes are the settings (``InputGainL``,
    ``InputGainR``, ``OutputLevelL``, ``OutputLevelR`` in dB, ``Mode``, ``Oversampling`` and the rest);
    the plist's 28-byte ``data`` holds none of them (the owner's sessions).
    The current snapshot's module, or None for any other state."""
    text = state.rstrip(b"\x00").lstrip()
    if not text.startswith((b"<?xml", b"<Session")):
        return None
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    if root.tag != "Session":
        return None
    current = root.get("CurrentSnapshot")
    slots = root.findall("Slot")
    slot = next((s for s in slots if s.get("SnapshotID") == current), None)
    module = slot.find("Module") if slot is not None else None
    if module is None:
        return None
    return {"snapshot": current, "snapshots": len(slots), "bypass": slot.get("Bypass") == "1",
            "model": slot.get("Model"), "params": dict(module.attrib)}
