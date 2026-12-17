#MenuTitle: Set Diacritics Sidebearings
# -*- coding: utf-8 -*-
# Description: Combining marks get RSB = 40 and LSB = |. Legacy (spacing) marks become auto-aligned components of their combining mark and follow its metrics.

__doc__ = """
Combining diacritics (category Mark, nonspacing; e.g. acutecomb): sets RSB =40 and LSB =| (equal to the RSB) on the glyph and syncs all layers.
Legacy diacritics (spacing marks; e.g. acute): no keys of their own. Each one is an auto-aligned component of its combining mark (acute → acutecomb, acute.case → acutecomb.case), so it follows the comb's metrics.
Legacy glyphs that already hold that component just get auto alignment turned on and their keys cleared. Empty ones are built from the comb. Legacy glyphs with other artwork are left alone and listed in the Macro Panel.
Overwrites existing LSB/RSB keys on these glyphs. Edit the settings at the top of the script to change the values.
"""

from GlyphsApp import Glyphs, GSComponent, Message

TITLE = "Set Diacritics Sidebearings"
LSB_KEY = "=|"
RSB_KEY = "=40"
COMB_SUFFIX = "comb"        # legacy "acute" follows "acutecomb", "acute.case" follows "acutecomb.case"
REPLACE_DRAWN = False       # True = also rebuild legacy glyphs that have other artwork as a comb component


def comb_name_for(name):
    base, dot, suffix = name.partition(".")
    return base + COMB_SUFFIX + dot + suffix


def clear_keys(glyph):
    glyph.leftMetricsKey = None
    glyph.rightMetricsKey = None
    for layer in glyph.layers:
        layer.leftMetricsKey = None
        layer.rightMetricsKey = None


def sync(glyph):
    # twice: LSB "=|" reads the RSB, which "=40" only sets in the same pass
    for _ in range(2):
        for layer in glyph.layers:
            layer.syncMetrics()


def set_comb(glyph):
    glyph.leftMetricsKey = LSB_KEY
    glyph.rightMetricsKey = RSB_KEY
    for layer in glyph.layers:
        # a layer-level key would override the glyph-level one
        layer.leftMetricsKey = None
        layer.rightMetricsKey = None
    sync(glyph)


def is_drawn(glyph, comb_name):
    """True if a master layer holds artwork other than the comb component."""
    for layer in glyph.layers:
        if layer.isMasterLayer and any(
            not (hasattr(s, "componentName") and s.componentName == comb_name) for s in layer.shapes
        ):
            return True
    return False


def follow_comb(glyph, comb_name):
    """Make the legacy glyph an auto-aligned component of its comb on every master layer."""
    clear_keys(glyph)
    for layer in glyph.layers:
        comps = [c for c in layer.components if c.componentName == comb_name]
        if comps and len(comps) == len(layer.shapes):
            for c in comps:
                c.automaticAlignment = True
        elif layer.isMasterLayer:
            layer.shapes = []
            comp = GSComponent(comb_name)
            layer.shapes.append(comp)
            comp.automaticAlignment = True
    sync(glyph)


def main():
    font = Glyphs.font
    if not font:
        raise RuntimeError("Open a font before running this script.")

    marks = [g for g in font.glyphs if g.category == "Mark"]
    if not marks:
        raise RuntimeError("No diacritics (category Mark) found in this font.")

    combs, legacy, no_comb = [], [], []
    for g in marks:
        if g.subCategory == "Spacing":
            if font.glyphs[comb_name_for(g.name)] is not None:
                legacy.append(g)
            else:
                no_comb.append(g.name)
        else:
            combs.append(g)

    drawn = [g.name for g in legacy if not REPLACE_DRAWN and is_drawn(g, comb_name_for(g.name))]
    done = [g for g in legacy if g.name not in drawn]
    font.disableUpdateInterface()
    try:
        for g in combs:
            set_comb(g)
        # combs first, so the legacy glyphs read their final metrics
        for g in done:
            follow_comb(g, comb_name_for(g.name))
    finally:
        font.enableUpdateInterface()

    print("✅ %s: %d combining marks → RSB %s, LSB %s." % (TITLE, len(combs), RSB_KEY, LSB_KEY))
    print("   %d legacy marks follow their comb (auto-aligned components)." % len(done))
    if drawn:
        print("   Left alone (other artwork; set REPLACE_DRAWN = True to rebuild): %s" % ", ".join(sorted(drawn)))
    if no_comb:
        print("   Legacy marks without a '%s' glyph, untouched: %s" % (COMB_SUFFIX, ", ".join(no_comb)))
    Glyphs.showNotification(TITLE, "%d combining, %d legacy marks updated." % (len(combs), len(done)))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        Message(str(e), TITLE)
