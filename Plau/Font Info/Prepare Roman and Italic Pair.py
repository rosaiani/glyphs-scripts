#MenuTitle: Prepare Roman and Italic Pair
# -*- coding: utf-8 -*-
# Description: Sets up two open files, a Roman and an Italic of the same family (both with a wght axis, each in its own file), so they export as a matching pair: an ital axis with 0 in the Roman and 1 in the Italic, one particle set per file (weights plus ital, with Bold/Italic/style-linking and weight classes), and one variable export per file with its file name and origin master.

__doc__ = """
Prepares a Roman file and an Italic file of one family, each with its own wght axis, so that Export Release Package (and Glyphs' own Export dialog) gives a matching set: static OTF/TTF with the right names and style linking, and two variable fonts that belong together.
In each file it:
  1. makes sure there is an ital axis (Italic, tag ital) and gives every master the ital value: 0 in the Roman, 1 in the Italic;
  2. rebuilds the particle set (Font Info > Exports > Particles): the weight particles from the table of the window (name, internal value, external value) and the ital particle ("Regular" 0, elidable, in the Roman; "Italic" 1 in the Italic). Every weight gets its weight class; 700 is Bold; the Italic file's weights are italic and linked to their upright style (ExtraLight Italic is linked to ExtraLight);
  3. makes sure there is a variable export, named Regular or Italic, with its file name (Family[wght] and Family-Italic[wght]), the origin master (the one at the 400 weight) and Decompose Components; existing values are kept;
  4. optionally names the family of the variable export "<Family> VF", so the variable fonts do not share a Windows family with the static ones.
Weights table: one line per weight, "Name, internal value, external value" (the internal value is the one of the masters, the external one the CSS weight). It is read from the particle set that the files already have, or filled with the usual ExtraLight to Black.
Italic naming: with the first option on, the weights of the Italic carry the word ("ExtraLight Italic", "Italic" for 400) and the ital particle is elidable; with it off, the weights are plain and the ital particle "Italic" supplies the word.
Nothing else in the files is touched: glyphs, features, kerning and metrics stay as they are. With "Report only" it only lists what it would change.
"""

from GlyphsApp import Glyphs, GSInstance, GSAxis, Message
import objc
import os
import vanilla

TITLE = "Prepare Roman and Italic Pair"
PREFIX = "com.plau.prepareRomanItalic."   # where the window remembers its options (Glyphs.defaults)
INSTANCETYPE_VARIABLE = 1                 # GSInstance.type of a variable export
INSTANCETYPE_PARTICLES = 4                # GSInstance.type of a particle set (there is no constant for it)
DEFAULT_WEIGHTS = [("ExtraLight", 200, 200), ("Light", 300, 300), ("Regular", 400, 400), ("Medium", 500, 500),
                   ("SemiBold", 600, 600), ("Bold", 700, 700), ("ExtraBold", 800, 800), ("Black", 900, 900)]


# ---- helpers that read the files ----------------------------------------------------------------------------------

def axis_of(font, tag):
    return next((a for a in font.axes if a.axisTag == tag), None)


def holder_of(font, kind):
    return next((i for i in font.instances if i.type == kind), None)


def is_italic_font(font):
    angles = [m.italicAngle for m in font.masters]
    name = os.path.basename(font.filepath or "")
    return any(a for a in angles) or "italic" in name.lower()


def plain_name(name):
    """A weight name of the table without the word Italic: "ExtraLight Italic" -> "ExtraLight", "Italic" -> "Regular"."""
    words = [w for w in str(name).split() if w != "Italic"]
    return " ".join(words) or "Regular"


def read_weights(font):
    """The weight table of the particle set that the font already has, or []."""
    holder, axis = holder_of(font, INSTANCETYPE_PARTICLES), axis_of(font, "wght")
    if holder is None or axis is None:
        return []
    return [(plain_name(p.name), p.internal, p.external if p.external is not None else p.internal) for p in holder.nameParticles[axis.axisId]]


def weights_to_text(rows):
    return "\n".join("%s, %g, %g" % row for row in rows)


def parse_weights(text):
    """(rows, problems) from the text of the window."""
    rows, problems = [], []
    for number, line in enumerate(str(text).splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split(",")]
        try:
            if len(parts) != 3 or not parts[0]:
                raise ValueError
            rows.append((parts[0], float(parts[1]), float(parts[2])))
        except ValueError:
            problems.append("line %d: %r is not 'Name, internal, external'" % (number, line.strip()))
    if rows and not any(r[2] == 400 and r[0] == "Regular" for r in rows):
        problems.append('there is no "Regular" at 400: the Regular is what the Italic is linked to')
    if len({r[0] for r in rows}) != len(rows) or len({r[2] for r in rows}) != len(rows):
        problems.append("two weights have the same name or the same external value")
    return rows, problems


def family_slug(font):
    return "".join(str(font.familyName).split())


# ---- the preparation ----------------------------------------------------------------------------------------------

def new_particle(name, internal, external=None, bold=False, italic=False, link_style=None, weight_class=None, elidable=False):
    particle = objc.lookUpClass("GSNameParticle").alloc().init()
    particle.name = name
    particle.internal = float(internal)
    if external is not None:
        particle.external = float(external)
    if italic:
        particle.setIsItalic_(True)
    if bold:
        particle.setIsBold_(True)
    if link_style:
        particle.setLinkStyle_(link_style)
    if weight_class:
        particle.setWeightClassValue_(int(weight_class))
    if elidable:
        particle.setIsElidable_(True)
    return particle


def prepare_font(font, italic, weights, italic_in_weights=True, vf_family=True, apply=True):
    """Prepares one file. Returns the list of what it changed (or would change, with apply=False)."""
    changes = []
    wght = axis_of(font, "wght")
    if wght is None:
        return ["SKIPPED: the file has no wght axis"]
    kind = "Italic" if italic else "Roman"

    # 1. the ital axis and the ital value of the masters
    ital = axis_of(font, "ital")
    if ital is None:
        changes.append("added the ital axis (Italic)")
        if apply:
            axis = GSAxis()
            axis.name = "Italic"
            axis.axisTag = "ital"
            font.axes.append(axis)
            ital = axis_of(font, "ital")
    if ital is not None or not apply:
        index = [a.axisTag for a in font.axes].index("ital") if ital is not None else len(font.axes)
        wanted = 1.0 if italic else 0.0
        wrong = [m.name for m in font.masters if len(m.axes) <= index or m.axes[index] != wanted]
        if wrong:
            changes.append("ital value %g on %d master(s)" % (wanted, len(wrong)))
            if apply:
                for master in font.masters:
                    values = list(master.axes)
                    values[index] = wanted
                    master.axes = values

    # 2. the particle set
    holder = holder_of(font, INSTANCETYPE_PARTICLES)
    if holder is None:
        changes.append("created the particle set %s" % ("Italic" if italic else "Regular"))
        if apply:
            holder = GSInstance.alloc().initWithType_(INSTANCETYPE_PARTICLES)
            holder.name = "Italic" if italic else "Regular"
            font.instances.append(holder)
    wanted_weights = []
    for name, internal, external in weights:
        shown = name
        if italic and italic_in_weights:
            shown = "Italic" if name == "Regular" else "%s Italic" % name
        wanted_weights.append((shown, internal, external, name))
    ital_name = "Italic" if italic else "Regular"
    ital_elidable = (not italic) or italic_in_weights
    if holder is not None:
        have = [(p.name, p.internal, p.external) for p in holder.nameParticles[wght.axisId]]
        same = have == [(w[0], float(w[1]), float(w[2])) for w in wanted_weights]
        if ital is not None:
            current = [(p.name, p.internal) for p in holder.nameParticles[ital.axisId]]
            same = same and current == [(ital_name, 1.0 if italic else 0.0)]
        if not same:
            changes.append("%d weight particles (%s) and the ital particle %s" % (len(wanted_weights), ", ".join(w[0] for w in wanted_weights), ital_name))
        if apply and not same:
            for axis in (wght, ital):
                if axis is not None:
                    for particle in list(holder.nameParticles[axis.axisId]):
                        holder.removeNameParticle_forAxisId_(particle, axis.axisId)
            for shown, internal, external, name in wanted_weights:
                holder.addNameParticle_forAxisId_(new_particle(
                    shown, internal, external, bold=(external == 700), italic=italic,
                    link_style=(name if italic and external not in (400, 700) else None), weight_class=external), wght.axisId)
            if ital is not None:
                holder.addNameParticle_forAxisId_(new_particle(ital_name, 1.0 if italic else 0.0, elidable=ital_elidable), ital.axisId)

    # 3. the variable export
    variable = holder_of(font, INSTANCETYPE_VARIABLE)
    slug = family_slug(font)
    tags = ",".join(a.axisTag for a in font.axes if a.axisTag != "ital")
    wanted_file = "%s%s[%s]" % (slug, "-Italic" if italic else "", tags)
    if variable is None:
        changes.append("created the variable export %s" % ("Italic" if italic else "Regular"))
        if apply:
            variable = GSInstance.alloc().initWithType_(INSTANCETYPE_VARIABLE)
            variable.name = "Italic" if italic else "Regular"
            font.instances.append(variable)
    if variable is not None:
        parameters = variable.customParameters
        if not parameters["fileName"]:
            changes.append("fileName %s" % wanted_file)
            if apply:
                parameters["fileName"] = wanted_file
        if not parameters["Variable Font Origin"]:
            regular = next((w for w in weights if w[2] == 400), None)
            origin = None
            if regular is not None:
                origin = min(font.masters, key=lambda m: abs(m.axes[[a.axisTag for a in font.axes].index("wght")] - regular[1]))
            changes.append("Variable Font Origin %s" % (origin.name if origin is not None else "?"))
            if apply and origin is not None:
                parameters["Variable Font Origin"] = origin.id
        if not parameters["Decompose Components"]:
            changes.append("Decompose Components")
            if apply:
                parameters["Decompose Components"] = 1
        if vf_family:
            wanted_family = "%s VF" % slug
            if variable.familyName != wanted_family:
                changes.append('variable family name "%s"' % wanted_family)
                if apply:
                    variable.familyName = wanted_family
    return ["%s: %s" % (kind, c) for c in changes]


def prepare_pair(roman, italic, weights, italic_in_weights=True, vf_family=True, apply=True):
    """Prepares both files. Returns the lines of the report."""
    report = []
    if roman is italic:
        return ["Choose two different files"]
    for font, is_italic in ((roman, False), (italic, True)):
        lines = prepare_font(font, is_italic, weights, italic_in_weights, vf_family, apply)
        label = os.path.basename(font.filepath or "") or str(font.familyName)
        report.append("%s (%s)" % (label, "Italic" if is_italic else "Roman"))
        report += ["   " + line for line in lines] or ["   nothing to change"]
    return report


# ---- the window ---------------------------------------------------------------------------------------------------

class PairWindow:
    def __init__(self):
        self.fonts = list(Glyphs.fonts)
        names = [os.path.basename(f.filepath or "") or str(f.familyName) for f in self.fonts]
        guess_italic = next((n for n, f in enumerate(self.fonts) if is_italic_font(f)), 1 if len(self.fonts) > 1 else 0)
        guess_roman = next((n for n in range(len(self.fonts)) if n != guess_italic), 0)
        self.w = vanilla.FloatingWindow((470, 400), TITLE)
        self.w.romanLabel = vanilla.TextBox((15, 15, 70, 17), "Roman")
        self.w.roman = vanilla.PopUpButton((90, 12, -15, 22), names)
        self.w.italicLabel = vanilla.TextBox((15, 45, 70, 17), "Italic")
        self.w.italic = vanilla.PopUpButton((90, 42, -15, 22), names)
        self.w.roman.set(guess_roman)
        self.w.italic.set(guess_italic)
        self.w.weightsLabel = vanilla.TextBox((15, 78, -15, 17), "Weights: Name, internal value, external value")
        rows = read_weights(self.fonts[guess_roman]) or read_weights(self.fonts[guess_italic]) or DEFAULT_WEIGHTS
        self.w.weights = vanilla.TextEditor((15, 98, -15, 170), weights_to_text(rows))
        self.w.words = vanilla.CheckBox((15, 278, -15, 20), 'Weights of the Italic carry the word ("ExtraLight Italic", "Italic")',
                                        value=bool(self.remembered("words", True)))
        self.w.vf = vanilla.CheckBox((15, 304, -15, 20), 'Family of the variable export: "<Family> VF"', value=bool(self.remembered("vf", True)))
        self.w.report = vanilla.CheckBox((15, 330, -15, 20), "Report only (change nothing)", value=False)
        self.w.cancel = vanilla.Button((15, -35, 100, 20), "Cancel", callback=lambda s: self.w.close())
        self.w.go = vanilla.Button((-115, -35, 100, 20), "Prepare", callback=self.run)
        self.w.setDefaultButton(self.w.go)
        self.w.open()

    @staticmethod
    def remembered(key, default):
        value = Glyphs.defaults[PREFIX + key]
        return default if value is None else value

    def run(self, sender):
        weights, problems = parse_weights(self.w.weights.get())
        if not weights or problems:
            Message("\n".join(problems) or "The weights table is empty", TITLE)
            return
        roman, italic = self.fonts[self.w.roman.get()], self.fonts[self.w.italic.get()]
        Glyphs.defaults[PREFIX + "words"] = bool(self.w.words.get())
        Glyphs.defaults[PREFIX + "vf"] = bool(self.w.vf.get())
        apply = not self.w.report.get()
        report = prepare_pair(roman, italic, weights, bool(self.w.words.get()), bool(self.w.vf.get()), apply)
        Glyphs.showMacroWindow()
        print("%s%s" % (TITLE, "" if apply else " (report only)"))
        print("\n".join(report))
        if apply:
            print("The files are changed but not saved: check them, then save.")
        self.w.close()


if __name__ == "__main__":
    if len(Glyphs.fonts) < 2:
        Message("Open the Roman and the Italic file first.", TITLE)
    else:
        PairWindow()
