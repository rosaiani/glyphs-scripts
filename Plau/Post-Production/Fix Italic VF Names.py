# -*- coding: utf-8 -*-
# Description: Fixes the instances of an italic-only variable font that Glyphs 4.2 exports without "Italic", such as "Regular" for the wght 400 (fvar instance, its PostScript name and the STAT elided fallback). Runs on a folder of exports, from the command line, or as a step of Export Release Package.

__doc__ = """
Glyphs 4.2 names one instance of an italic-only variable font wrongly. An italic file with only a wght axis (no ital axis)
exports every fvar instance right ("Light Italic", "Medium Italic", ...) except the one at wght 400, which comes out as
"Regular" with the PostScript name <Family>VF-Regular (the same as the roman VF), and the STAT ElidedFallbackNameID also
points to "Regular". Nothing in the Glyphs interface changes this (particles, Italic of, Is Elidable, name table
parameters), so the file is fixed after the export, with fontTools.

The fix only touches variable fonts that are italic only:
  - it has an fvar table;
  - the italic bit of OS/2 fsSelection (bit 0) or the italic bit of head macStyle (bit 1) is set;
  - it has no ital or slnt axis.
Anything else is left alone.

With more than one axis (wght + opsz) Glyphs can leave the word Italic out of every instance ("Light", "Black Small"), so the
italic VF and the roman VF share their PostScript names. Then:
  - exactly one fvar instance named "Regular": its name becomes "Italic" and, if it has a PostScript name,
    <PostScript prefix>-Italic (the prefix is nameID 25, or the part of nameID 6 before the "-");
  - every other instance without Italic (or Oblique, Slanted) in its name gets it at the end: "Light" becomes "Light Italic" and
    Family-Light becomes Family-LightItalic;
  - the STAT elided fallback that is "Regular" becomes nameID 2 if that is "Italic", otherwise a new "Italic" name;
  - every instance already has its Italic (Glyphs already right): nothing is changed, with a warning;
  - more than one "Regular": it stops with an error and saves nothing.
Existing name records are never edited, because other IDs can point to them: new names are added (or reused) with addName.

Command line (.ttf, .otf, .woff and .woff2; files, or folders searched recursively):
    python3 "Fix Italic VF Names.py" SabidaSlab-Italic[wght].ttf          # writes SabidaSlab-Italic[wght]-fixed.ttf next to it
    python3 "Fix Italic VF Names.py" Output/26.12.10 --out fixed          # into another folder (the sub-folders are kept)
    python3 "Fix Italic VF Names.py" Output/26.12.10 --overwrite          # over the originals (only with this option)
    python3 "Fix Italic VF Names.py" font.ttf --dry-run                   # only shows before and after
From the Glyphs Script menu: choose the fonts or folders, copies are written next to them.
Export Release Package runs it by itself on every variable font it exports.
"""

import os
import sys

from fontTools.ttLib import TTFont

TITLE = "Fix Italic VF Names"
FONT_EXTENSIONS = (".ttf", ".otf", ".woff", ".woff2")
COPY_SUFFIX = "-fixed"
NO_POSTSCRIPT_NAME = 0xFFFF
WINDOWS_ONLY = ((3, 1, 0x409),)   # addName adds a Mac (platform 1) record too, unless told otherwise; Fontspector fails Mac names
STAT_ELIDABLE = 0x0002
ITALIC_WORDS = ("italic", "oblique", "slanted")


class ItalicVFError(Exception):
    """The font is an italic-only variable font that cannot be fixed safely: nothing is saved."""


def _name(font, name_id):
    return font["name"].getDebugName(name_id) if name_id not in (None, NO_POSTSCRIPT_NAME) else None


def is_italic_only_vf(font):
    """(True, "") for an italic-only variable font, otherwise (False, why not)."""
    if "fvar" not in font:
        return False, "not a variable font"
    italic = bool("OS/2" in font and font["OS/2"].fsSelection & 1) or bool("head" in font and font["head"].macStyle & 2)
    if not italic:
        return False, "not italic (no italic bit in OS/2 fsSelection or head macStyle)"
    tags = [axis.axisTag for axis in font["fvar"].axes]
    for tag in ("ital", "slnt"):
        if tag in tags:
            return False, "has a %s axis" % tag
    return True, ""


def describe(font):
    """Lines with every fvar instance (wght, name, PostScript name) and the STAT elided fallback."""
    lines = []
    tags = [axis.axisTag for axis in font["fvar"].axes]
    for instance in font["fvar"].instances:
        coords = ", ".join("%s %g" % (tag, instance.coordinates.get(tag, 0)) for tag in tags)
        ps = _name(font, getattr(instance, "postscriptNameID", NO_POSTSCRIPT_NAME))
        lines.append("   %s: %s%s" % (coords, _name(font, instance.subfamilyNameID),
                                      " / " + ps if ps else ""))
    if "STAT" in font and hasattr(font["STAT"].table, "ElidedFallbackNameID"):
        lines.append("   elided fallback: %s" % _name(font, font["STAT"].table.ElidedFallbackNameID))
    return lines


def fix_stat_ital(font):
    """The STAT of an italic-only VF that Glyphs copied from the roman one: its ital axis value is 0 "Regular" (elidable, linked to 1).
    In an italic file it must be 1 "Italic", not elidable (Fontspector: wrong-ital-axis-value, wrong-ital-axis-flag).
    Returns True if something changed."""
    if "STAT" not in font or not getattr(font["STAT"].table, "AxisValueArray", None) or not font["STAT"].table.DesignAxisRecord:
        return False
    table, name = font["STAT"].table, font["name"]
    tags = [axis.AxisTag for axis in table.DesignAxisRecord.Axis]
    if "ital" not in tags:
        return False
    index, changed = tags.index("ital"), False
    for value in table.AxisValueArray.AxisValue:
        if getattr(value, "AxisIndex", None) != index or value.Format not in (1, 3) or value.Value != 0:
            continue
        value.Value = 1.0
        value.Flags &= ~STAT_ELIDABLE
        value.ValueNameID = 2 if name.getDebugName(2) == "Italic" else name.addName("Italic", minNameID=256, platforms=WINDOWS_ONLY)
        if value.Format == 3:   # the link to 1 means nothing once the value is 1
            value.Format = 1
            del value.LinkedValue
        changed = True
    return changed


def fix_stat_italic_words(font):
    """The STAT axis values of the weight (and any other axis but ital and slnt) of an italic-only VF that Glyphs names "ExtraLight Italic",
    "Light Italic" ... and "Italic" for the 400: the word Italic belongs to the ital axis value only (Fontspector: bad-italic, STAT_strings).
    "ExtraLight Italic" becomes "ExtraLight" and a bare "Italic" becomes "Regular". Returns True if something changed."""
    if "STAT" not in font or not getattr(font["STAT"].table, "AxisValueArray", None) or not font["STAT"].table.DesignAxisRecord:
        return False
    table, name = font["STAT"].table, font["name"]
    tags = [axis.AxisTag for axis in table.DesignAxisRecord.Axis]
    changed = False
    for value in table.AxisValueArray.AxisValue:
        indexes = [value.AxisIndex] if value.Format in (1, 2, 3) else [r.AxisIndex for r in value.AxisValueRecord]
        if any(tags[i] in ("ital", "slnt") for i in indexes):
            continue
        words = (name.getDebugName(value.ValueNameID) or "").split()
        if "Italic" not in words:
            continue
        clean = " ".join(w for w in words if w != "Italic") or "Regular"
        value.ValueNameID = name.addName(clean, minNameID=256, platforms=WINDOWS_ONLY)
        changed = True
    return changed


def has_italic(text):
    return any(word in (text or "").lower() for word in ITALIC_WORDS)


def fix_upright_names(font):
    """Adds Italic to the name and the PostScript name of every instance that has no italic word, except "Regular" (fix_font handles it).
    Returns how many instances changed."""
    name, changed = font["name"], 0
    for instance in font["fvar"].instances:
        style = _name(font, instance.subfamilyNameID)
        ps = _name(font, getattr(instance, "postscriptNameID", NO_POSTSCRIPT_NAME))
        if not style or style == "Regular" or has_italic(style):
            continue
        instance.subfamilyNameID = name.addName("%s Italic" % style, minNameID=256, platforms=WINDOWS_ONLY)
        if ps and not has_italic(ps.split("-", 1)[-1]):
            instance.postscriptNameID = name.addName("%s%s" % (ps, "Italic" if "-" in ps else "-Italic"), minNameID=256, platforms=WINDOWS_ONLY)
        changed += 1
    return changed


def fix_font(font):
    """Fixes an open TTFont in place. Returns (status, message), where status is
    "fixed", "skipped" (not an italic-only VF) or "nothing" (every instance has its Italic, nothing to fix).
    Raises ItalicVFError when more than one instance is named "Regular"."""
    ok, why = is_italic_only_vf(font)
    if not ok:
        return "skipped", why
    name = font["name"]
    regular = [i for i in font["fvar"].instances if _name(font, i.subfamilyNameID) == "Regular"]
    if len(regular) > 1:
        raise ItalicVFError('%d instances are named "Regular", expected one' % len(regular))
    added = fix_upright_names(font)
    if not regular:
        if added:
            fix_stat_ital(font)
            fix_stat_italic_words(font)
            return "fixed", "%d instances without Italic in their names got it" % added
        if fix_stat_ital(font) | fix_stat_italic_words(font):
            return "fixed", 'no instance is named "Regular", only the STAT was fixed (ital axis 0 Regular -> 1 Italic, no "Italic" in the other axes values)'
        return "nothing", 'no instance is named "Regular" (Glyphs already named it right), nothing changed'
    instance = regular[0]
    prefix = name.getDebugName(25) or (name.getDebugName(6) or "").split("-")[0]
    instance.subfamilyNameID = name.addName("Italic", minNameID=256, platforms=WINDOWS_ONLY)
    if getattr(instance, "postscriptNameID", NO_POSTSCRIPT_NAME) != NO_POSTSCRIPT_NAME:
        if not prefix:
            raise ItalicVFError("the font has no PostScript name (nameID 25 or 6) to build the instance PostScript name from")
        instance.postscriptNameID = name.addName("%s-Italic" % prefix, minNameID=256, platforms=WINDOWS_ONLY)
    if "STAT" in font and hasattr(font["STAT"].table, "ElidedFallbackNameID"):
        stat = font["STAT"].table
        if _name(font, stat.ElidedFallbackNameID) == "Regular":
            stat.ElidedFallbackNameID = 2 if name.getDebugName(2) == "Italic" else name.addName("Italic", minNameID=256, platforms=WINDOWS_ONLY)
    fix_stat_ital(font)
    fix_stat_italic_words(font)
    return "fixed", 'the "Regular" instance is now "Italic", %d others got Italic at the end' % added


def copy_path(path):
    base, extension = os.path.splitext(path)
    return base + COPY_SUFFIX + extension


def fix_file(path, destination=None, overwrite=False, dry_run=False, log=print):
    """Fixes one font file. Saves to `destination`, or over the original with overwrite=True, or next to it with the
    "-fixed" suffix. Prints the instances before and after. Returns "fixed", "skipped" or "nothing".
    Raises ItalicVFError (and saves nothing) if the font cannot be fixed safely."""
    font = TTFont(path, recalcTimestamp=False)   # the flavor (woff, woff2) is kept when saving
    ok, why = is_italic_only_vf(font)
    if not ok:
        log("%s: skipped, %s" % (os.path.basename(path), why))
        return "skipped"
    before = describe(font)
    status, message = fix_font(font)
    if status == "nothing":
        log("WARNING %s: %s" % (os.path.basename(path), message))
        return status
    log("%s: before" % os.path.basename(path))
    log("\n".join(before))
    log("%s: after" % os.path.basename(path))
    log("\n".join(describe(font)))
    if dry_run:
        return status
    target = path if overwrite else (destination or copy_path(path))
    if destination:
        os.makedirs(os.path.dirname(os.path.abspath(destination)), exist_ok=True)
    font.save(target)
    log("   saved %s" % target)
    return status


def collect_fonts(paths):
    """(file, root) pairs for files and, recursively, folders; root is the folder given (None for a file)."""
    found = []
    for path in paths:
        if os.path.isdir(path):
            for folder, _, names in sorted(os.walk(path)):
                for name in sorted(names):
                    if name.lower().endswith(FONT_EXTENSIONS) and not name.startswith(".") and not os.path.splitext(name)[0].endswith(COPY_SUFFIX):
                        found.append((os.path.join(folder, name), path))
        elif os.path.isfile(path) and path.lower().endswith(FONT_EXTENSIONS):
            found.append((path, None))
        else:
            print("not a font or folder: %s" % path, file=sys.stderr)
    return found


def process(paths, out_dir=None, overwrite=False, dry_run=False, log=print):
    """Runs fix_file over files and folders. Returns (counts by status, list of errors)."""
    counts = {"fixed": 0, "skipped": 0, "nothing": 0}
    errors = []
    for path, root in collect_fonts(paths):
        destination = None
        if out_dir and not overwrite:
            relative = os.path.relpath(path, root) if root else os.path.basename(path)
            destination = os.path.join(out_dir, relative)
        try:
            counts[fix_file(path, destination, overwrite, dry_run, log)] += 1
        except Exception as e:   # one bad font does not stop the others
            errors.append("%s: %s: %s" % (path, type(e).__name__, e))
            log("ERROR %s" % errors[-1])
    return counts, errors


def main_cli(args):
    import argparse
    parser = argparse.ArgumentParser(prog="Fix Italic VF Names.py", description="Fixes the Regular instance name of italic-only variable fonts.")
    parser.add_argument("paths", nargs="+", help="font files or folders (searched recursively)")
    parser.add_argument("--out", metavar="FOLDER", help="write the fixed copies into this folder")
    parser.add_argument("--overwrite", action="store_true", help="save over the original files")
    parser.add_argument("--dry-run", action="store_true", help="show before and after without saving")
    options = parser.parse_args(args)
    counts, errors = process(options.paths, options.out, options.overwrite, options.dry_run)
    print("%d fixed, %d without a Regular instance, %d skipped (not an italic-only variable font), %d errors"
          % (counts["fixed"], counts["nothing"], counts["skipped"], len(errors)))
    return 1 if errors else 0


def main_glyphs():
    from vanilla.dialogs import getFile
    from GlyphsApp import Glyphs, Message
    chosen = getFile(message="Choose the exported fonts or the release folder", allowsMultipleSelection=True, canChooseDirectories=True)
    if not chosen:
        return
    lines = []
    counts, errors = process([str(p) for p in chosen], log=lines.append)
    Glyphs.showMacroWindow()
    print("\n".join(lines))
    text = "%d fixed (copies next to the originals), %d without a Regular instance, %d skipped." % (counts["fixed"], counts["nothing"], counts["skipped"])
    if errors:
        text += "\n\nProblems:\n" + "\n".join(errors)
    Message(text, TITLE)


if __name__ == "__main__":
    try:
        from GlyphsApp import Glyphs  # only importable inside Glyphs
    except ImportError:
        Glyphs = None
    if Glyphs is None or len(sys.argv) > 1:
        sys.exit(main_cli(sys.argv[1:]))
    main_glyphs()
