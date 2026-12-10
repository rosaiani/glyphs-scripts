# -*- coding: utf-8 -*-
"""Tests of "Fix Italic VF Names.py" on minimal variable fonts built with fontTools.
Run:  python3 -m unittest discover -s "Plau/Post-Production/tests" -v"""
import importlib.util
import os
import shutil
import tempfile
import unittest

from fontTools.fontBuilder import FontBuilder
from fontTools.otlLib.builder import buildStatTable
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "Fix Italic VF Names.py")
spec = importlib.util.spec_from_file_location("fix_italic_vf", SCRIPT)
fix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fix)

try:
    import brotli  # noqa: F401
    HAS_BROTLI = True
except ImportError:
    HAS_BROTLI = False

WEIGHTS = [(300, "Light"), (400, "Regular"), (500, "Medium"), (700, "Bold")]


def build_vf(path, italic=True, ital_axis=False, mac_style_only=False, regular_count=1, ps_names=True, stat=True, name2=None, stat_ital=True):
    """A tiny variable TTF. italic: styled as italic. regular_count: how many fvar instances are named Regular."""
    style = "Italic" if italic else "Regular"
    prefix = "TestSlabVF"
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "A"])
    fb.setupCharacterMap({65: "A"})
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0)); pen.lineTo((0, 700)); pen.lineTo((500, 700)); pen.closePath()
    glyph = pen.glyph()
    fb.setupGlyf({".notdef": glyph, "A": glyph})
    fb.setupHorizontalMetrics({".notdef": (500, 0), "A": (500, 0)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Test Slab", "styleName": name2 or style})
    fb.setupOS2(fsSelection=(0x01 if (italic and not mac_style_only) else 0x40), usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    if italic:   # fsSelection and macStyle agree, except in the test of the macStyle-only case
        fb.font["head"].macStyle |= 2
    axes = [("wght", 300, 400, 700, "Weight")]
    if ital_axis:
        axes.append(("ital", 0, 1, 1, "Italic"))
    instances = []
    seen_regular = 0
    for wght, label in WEIGHTS:
        if label == "Regular":
            seen_regular += 1
            if seen_regular > 1:
                continue
        text = label if not italic else ("Italic" if label == "Regular" else label + " Italic")
        if label == "Regular":
            text = "Regular"   # what Glyphs 4.2 writes for the 400 instance of an italic-only VF
        location = {"wght": wght}
        if ital_axis:
            location["ital"] = 1 if italic else 0
        entry = {"location": location, "stylename": text}
        if ps_names:
            entry["postscriptfontname"] = "%s-%s" % (prefix, text.replace(" ", ""))
        instances.append(entry)
    if regular_count > 1:   # a second instance named Regular, at another wght
        location = {"wght": 600}
        if ital_axis:
            location["ital"] = 1 if italic else 0
        entry = {"location": location, "stylename": "Regular"}
        if ps_names:
            entry["postscriptfontname"] = "%s-Regular" % prefix
        instances.append(entry)
    fb.setupFvar(axes, instances)
    name = fb.font["name"]
    name.setName("%s-%s" % (prefix, style), 6, 3, 1, 0x409)
    name.setName(prefix, 25, 3, 1, 0x409)
    name.setName(style, 17, 3, 1, 0x409)
    if stat:
        stat_axes = [dict(tag="wght", name="Weight", ordering=0, values=[dict(value=300, name="Light Italic" if italic else "Light"),
                                                                        dict(value=400, name="Italic" if italic else "Regular", flags=2, linkedValue=700),
                                                                        dict(value=700, name="Bold Italic" if italic else "Bold")])]
        if stat_ital:   # what Glyphs writes for the ital axis, also in the italic file: 0 Regular, elidable, linked to 1
            stat_axes.append(dict(tag="ital", name="Italic", ordering=1, values=[dict(value=0, name="Regular", flags=2, linkedValue=1)]))
        buildStatTable(fb.font, stat_axes, elidedFallbackName="Regular")
    fb.save(path)
    return path


def instance_rows(path):
    font = TTFont(path)
    name = font["name"]
    rows = []
    for i in font["fvar"].instances:
        ps = i.postscriptNameID
        rows.append((i.coordinates["wght"], name.getDebugName(i.subfamilyNameID),
                     name.getDebugName(ps) if ps != 0xFFFF else None))
    return rows, name.getDebugName(font["STAT"].table.ElidedFallbackNameID) if "STAT" in font else None


class FixItalicVFTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="fix-italic-vf-")
        self.log = []

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.dir, name)

    def test_italic_vf_regular_instance_becomes_italic(self):
        src = build_vf(self.path("Italic.ttf"))
        rows_before, elided_before = instance_rows(src)
        self.assertIn((400, "Regular", "TestSlabVF-Regular"), rows_before)
        self.assertEqual(elided_before, "Regular")
        names_before = {(r.nameID, r.toUnicode()) for r in TTFont(src)["name"].names}
        self.assertEqual(fix.fix_file(src, log=self.log.append), "fixed")
        out = fix.copy_path(src)
        rows, elided = instance_rows(out)
        by_wght = dict((w, (n, p)) for w, n, p in rows)
        self.assertEqual(by_wght[400], ("Italic", "TestSlabVF-Italic"))
        self.assertEqual(elided, "Italic")
        for wght, name, ps in rows_before:   # the other instances are identical
            if wght != 400:
                self.assertEqual(by_wght[wght], (name, ps))
        # the old records are still there: nothing was edited, only added
        names_after = {(r.nameID, r.toUnicode()) for r in TTFont(out)["name"].names}
        self.assertTrue(names_before <= names_after)
        # nameID 2 is "Italic": the elided fallback reuses it instead of adding a record
        self.assertEqual(TTFont(out)["STAT"].table.ElidedFallbackNameID, 2)
        text = "\n".join(self.log)
        self.assertIn("before", text)
        self.assertIn("400: Regular / TestSlabVF-Regular", text)
        self.assertIn("400: Italic / TestSlabVF-Italic", text)

    def test_no_mac_name_records_are_added(self):
        src = build_vf(self.path("Italic.ttf"), name2="Oblique")
        mac = lambda path: sorted((r.nameID, r.toUnicode()) for r in TTFont(path)["name"].names if r.platformID == 1)
        before = mac(src)   # the test font builder writes some Mac records itself; the fix must not add any
        fix.fix_file(src, log=self.log.append)
        self.assertEqual(mac(fix.copy_path(src)), before)
        windows = {r.toUnicode() for r in TTFont(fix.copy_path(src))["name"].names if r.platformID == 3}
        self.assertIn("Italic", windows)

    def stat_ital(self, path):
        font = TTFont(path)
        table = font["STAT"].table
        index = [a.AxisTag for a in table.DesignAxisRecord.Axis].index("ital")
        values = [v for v in table.AxisValueArray.AxisValue if v.AxisIndex == index]
        return font, values

    def test_stat_ital_axis_value_becomes_1_italic_not_elidable(self):
        src = build_vf(self.path("Italic.ttf"))
        font, values = self.stat_ital(src)
        self.assertEqual((values[0].Value, values[0].Flags & 2), (0, 2))
        fix.fix_file(src, log=self.log.append)
        font, values = self.stat_ital(fix.copy_path(src))
        self.assertEqual(len(values), 1)
        self.assertEqual((values[0].Value, values[0].Flags & 2, font["name"].getDebugName(values[0].ValueNameID)), (1, 0, "Italic"))
        self.assertFalse(hasattr(values[0], "LinkedValue"))

    def test_stat_ital_is_fixed_even_when_the_instance_name_was_already_right(self):
        src = build_vf(self.path("Italic.ttf"))
        font = TTFont(src)
        for i in font["fvar"].instances:   # Glyphs already named the 400 instance right
            if font["name"].getDebugName(i.subfamilyNameID) == "Regular":
                i.subfamilyNameID = font["name"].addName("Italic", minNameID=256, platforms=((3, 1, 0x409),))
        font.save(src)
        self.assertEqual(fix.fix_file(src, log=self.log.append), "fixed")
        self.assertEqual(self.stat_ital(fix.copy_path(src))[1][0].Value, 1)
        self.log.clear()
        self.assertEqual(fix.fix_file(fix.copy_path(src), log=self.log.append), "nothing")

    def test_stat_weight_values_lose_the_word_italic(self):
        src = build_vf(self.path("Italic.ttf"))
        def weights(path):
            font = TTFont(path)
            table = font["STAT"].table
            return {v.Value: font["name"].getDebugName(v.ValueNameID) for v in table.AxisValueArray.AxisValue if v.AxisIndex == 0}
        self.assertEqual(weights(src), {300: "Light Italic", 400: "Italic", 700: "Bold Italic"})
        fix.fix_file(src, log=self.log.append)
        self.assertEqual(weights(fix.copy_path(src)), {300: "Light", 400: "Regular", 700: "Bold"})
        font = TTFont(fix.copy_path(src))
        self.assertEqual([v.Flags for v in font["STAT"].table.AxisValueArray.AxisValue if v.AxisIndex == 0 and v.Value == 400], [2])   # still elidable

    def test_roman_stat_is_not_touched(self):
        src = build_vf(self.path("Roman.ttf"), italic=False)
        self.assertEqual(fix.fix_file(src, log=self.log.append), "skipped")
        self.assertEqual(self.stat_ital(src)[1][0].Value, 0)

    def test_original_is_untouched_without_overwrite(self):
        src = build_vf(self.path("Italic.ttf"))
        with open(src, "rb") as f:
            original = f.read()
        fix.fix_file(src, log=self.log.append)
        with open(src, "rb") as f:
            self.assertEqual(f.read(), original)
        self.assertTrue(os.path.exists(fix.copy_path(src)))

    def test_overwrite_only_with_the_option(self):
        src = build_vf(self.path("Italic.ttf"))
        fix.fix_file(src, overwrite=True, log=self.log.append)
        rows, elided = instance_rows(src)
        self.assertIn((400, "Italic", "TestSlabVF-Italic"), rows)
        self.assertFalse(os.path.exists(fix.copy_path(src)))

    def test_dry_run_saves_nothing(self):
        src = build_vf(self.path("Italic.ttf"))
        self.assertEqual(fix.fix_file(src, dry_run=True, log=self.log.append), "fixed")
        self.assertEqual(os.listdir(self.dir), ["Italic.ttf"])

    def test_elided_fallback_gets_a_new_italic_name_when_name_id_2_is_not_italic(self):
        src = build_vf(self.path("Italic.ttf"), name2="Oblique")
        fix.fix_file(src, log=self.log.append)
        out = fix.copy_path(src)
        font = TTFont(out)
        elided = font["STAT"].table.ElidedFallbackNameID
        self.assertGreaterEqual(elided, 256)
        self.assertEqual(font["name"].getDebugName(elided), "Italic")

    def test_no_postscript_names_leaves_them_unset(self):
        src = build_vf(self.path("Italic.ttf"), ps_names=False)
        fix.fix_file(src, log=self.log.append)
        font = TTFont(fix.copy_path(src))
        self.assertTrue(all(i.postscriptNameID == 0xFFFF for i in font["fvar"].instances))
        self.assertIn((400, "Italic", None), instance_rows(fix.copy_path(src))[0])

    def test_italic_detected_by_mac_style_alone(self):
        src = build_vf(self.path("Italic.ttf"), mac_style_only=True)
        self.assertEqual(fix.fix_file(src, log=self.log.append), "fixed")

    def test_roman_vf_is_not_touched(self):
        src = build_vf(self.path("Roman.ttf"), italic=False)
        self.assertEqual(fix.fix_file(src, log=self.log.append), "skipped")
        self.assertEqual(os.listdir(self.dir), ["Roman.ttf"])
        self.assertIn("not italic", "\n".join(self.log))

    def test_vf_with_ital_axis_is_not_touched(self):
        src = build_vf(self.path("Both.ttf"), italic=True, ital_axis=True)
        self.assertEqual(fix.fix_file(src, log=self.log.append), "skipped")
        self.assertEqual(os.listdir(self.dir), ["Both.ttf"])
        self.assertIn("ital axis", "\n".join(self.log))

    def test_static_font_is_not_touched(self):
        src = build_vf(self.path("Italic.ttf"))
        font = TTFont(src)
        del font["fvar"]
        font.save(src)
        self.assertEqual(fix.fix_file(src, log=self.log.append), "skipped")
        self.assertIn("not a variable font", "\n".join(self.log))

    def test_already_fixed_font_is_left_alone_with_a_warning(self):
        src = build_vf(self.path("Italic.ttf"))
        fix.fix_file(src, log=self.log.append)
        fixed = fix.copy_path(src)
        self.log.clear()
        self.assertEqual(fix.fix_file(fixed, log=self.log.append), "nothing")
        self.assertIn("WARNING", self.log[0])
        self.assertFalse(os.path.exists(fix.copy_path(fixed)))

    def test_two_regular_instances_stop_with_an_error_and_save_nothing(self):
        src = build_vf(self.path("Italic.ttf"), regular_count=2)
        with self.assertRaises(fix.ItalicVFError):
            fix.fix_file(src, log=self.log.append)
        self.assertEqual(os.listdir(self.dir), ["Italic.ttf"])
        self.assertEqual(fix.fix_file.__name__, "fix_file")

    def test_folder_run_keeps_structure_and_reports_errors(self):
        os.makedirs(self.path("release/02. Webfont"))
        build_vf(self.path("release/Italic.ttf"))
        build_vf(self.path("release/Roman.ttf"), italic=False)
        build_vf(self.path("release/02. Webfont/Italic2.ttf"), regular_count=2)
        out = self.path("out")
        counts, errors = fix.process([self.path("release")], out_dir=out, log=self.log.append)
        self.assertEqual(counts, {"fixed": 1, "skipped": 1, "nothing": 0})
        self.assertEqual(len(errors), 1)
        self.assertTrue(os.path.exists(os.path.join(out, "Italic.ttf")))
        self.assertFalse(os.path.exists(os.path.join(out, "Roman.ttf")))
        self.assertFalse(os.path.exists(os.path.join(out, "02. Webfont", "Italic2.ttf")))

    def test_cli_default_writes_next_to_the_original(self):
        src = build_vf(self.path("Italic.ttf"))
        self.assertEqual(fix.main_cli([src]), 0)
        self.assertTrue(os.path.exists(fix.copy_path(src)))

    def test_cli_exit_code_is_1_on_error(self):
        src = build_vf(self.path("Italic.ttf"), regular_count=2)
        self.assertEqual(fix.main_cli([src]), 1)

    def test_otf_flavored_formats_are_collected(self):
        for name in ("a.ttf", "b.otf", "c.woff", "d.woff2", "e.txt", ".hidden.ttf", "f-fixed.ttf"):
            open(self.path(name), "wb").close()
        found = sorted(os.path.basename(p) for p, _ in fix.collect_fonts([self.dir]))
        self.assertEqual(found, ["a.ttf", "b.otf", "c.woff", "d.woff2"])

    @unittest.skipUnless(HAS_BROTLI, "brotli is not installed")
    def test_woff2_is_fixed_and_stays_woff2(self):
        src = build_vf(self.path("Italic.ttf"))
        font = TTFont(src)
        font.flavor = "woff2"
        woff2 = self.path("Italic.woff2")
        font.save(woff2)
        self.assertEqual(fix.fix_file(woff2, log=self.log.append), "fixed")
        out = fix.copy_path(woff2)
        fixed = TTFont(out)
        self.assertEqual(fixed.flavor, "woff2")
        self.assertIn((400, "Italic", "TestSlabVF-Italic"), instance_rows(out)[0])

    def test_woff_is_fixed_and_stays_woff(self):
        src = build_vf(self.path("Italic.ttf"))
        font = TTFont(src)
        font.flavor = "woff"
        woff = self.path("Italic.woff")
        font.save(woff)
        self.assertEqual(fix.fix_file(woff, log=self.log.append), "fixed")
        self.assertEqual(TTFont(fix.copy_path(woff)).flavor, "woff")


if __name__ == "__main__":
    unittest.main()
