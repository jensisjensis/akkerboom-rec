#!/usr/bin/env python3
"""Erzeugt FolkFriend-JSON-Dateien aus einer ABC-Datei.

Aufruf:
    python mache_folkfriend_json.py MEINEABC.abc

Ausgabe im Verzeichnis der ABC-Datei:
    folkfriend-non-user-data.json
    nud-meta.json

Die Verarbeitung orientiert sich am bereitgestellten ABC-to-FolkFriend-HTML:
- Der erste deklarierte ABC-Voice-Teil wird verwendet.
- K:none wird als C-Dur behandelt.
- Melodien werden, soweit möglich, oktavweise in MIDI 48–95 verschoben.
- Akkorde werden mit ihrem höchsten Ton repräsentiert.
- Einfache Wiederholungen werden expandiert.
- Tunes mit weniger als vier erkannten Takten oder ohne I:-Feld
  werden übersprungen.
"""

import argparse
import json
import math
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path


MIDI_LOW = 48
MIDI_HIGH = 95
CONTOUR_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUV"

NATURAL = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# Tonika der Dur-Tonarten nach Anzahl der Vorzeichen.
MAJOR_SIGNATURES = {
    0: ("C", 0), 1: ("Db", -5), 2: ("D", 2), 3: ("Eb", -3),
    4: ("E", 4), 5: ("F", -1), 6: ("F#", 6), 7: ("G", 1),
    8: ("Ab", -4), 9: ("A", 3), 10: ("Bb", -2), 11: ("B", 5),
}
SHARP_ORDER = ["F", "C", "G", "D", "A", "E", "B"]
FLAT_ORDER = ["B", "E", "A", "D", "G", "C", "F"]

MODE_OFFSETS = {
    "": 0, "maj": 0, "major": 0, "ion": 0, "ionian": 0,
    "dor": 2, "dorian": 2, "phr": 4, "phrygian": 4,
    "lyd": 5, "lydian": 5, "mix": 7, "mixolydian": 7,
    "min": 9, "minor": 9, "m": 9, "aeo": 9, "aeol": 9,
    "aeolian": 9, "loc": 11, "locrian": 11,
}
MODE_SUFFIX = {
    "": "maj", "maj": "maj", "major": "maj", "ion": "maj",
    "ionian": "maj", "dor": "dor", "dorian": "dor",
    "phr": "phr", "phrygian": "phr", "lyd": "lyd",
    "lydian": "lyd", "mix": "mix", "mixolydian": "mix",
    "min": "min", "minor": "min", "m": "min", "aeo": "min",
    "aeol": "min", "aeolian": "min", "loc": "loc",
    "locrian": "loc",
}

FIELD_RE = re.compile(r"^\s*([A-Za-z+])\s*:\s*(.*)$")
NOTE_RE = re.compile(
    r"^(\^{1,2}|_{1,2}|=)?([A-Ga-g])([,']*)(\d+)?(\/+\d*)?-?$"
)
BAR_RE = re.compile(r"::|:\|:|\|:|:\||\|\]|\[\||\|\||\|")


class TuneError(Exception):
    """Fehler beim Verarbeiten eines einzelnen ABC-Tunes."""


class NoMelodyNotesError(TuneError):
    """Der Tune enthält keine erkannten Melodietöne."""


def slugify(text):
    text = unicodedata.normalize("NFD", text or "untitled")
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text or "untitled"


def split_tunes(text):
    blocks = []
    current = []

    for line in text.replace("\r", "").split("\n"):
        if re.match(r"^\s*X\s*:", line, re.IGNORECASE) and current:
            blocks.append("\n".join(current))
            current = []
        current.append(line)

    if current:
        blocks.append("\n".join(current))

    return [
        block for block in blocks
        if re.search(r"^\s*(?:X|T|K)\s*:", block, re.IGNORECASE | re.MULTILINE)
    ]


def header_values(block, name):
    pattern = re.compile(
        rf"^\s*{re.escape(name)}\s*:\s*(.*)$",
        re.IGNORECASE | re.MULTILINE,
    )
    return [match.group(1).strip() for match in pattern.finditer(block)]


def header_field(block, name, fallback=""):
    values = header_values(block, name)
    return values[0] if values else fallback


def parse_fraction(text, fallback):
    if not text:
        return fallback

    match = re.fullmatch(r"\s*(\d+)(?:/(\d+))?\s*", text)
    if not match:
        return fallback

    numerator = int(match.group(1))
    denominator = int(match.group(2) or 1)
    if denominator == 0:
        return fallback

    value = numerator / denominator
    return value if value > 0 else fallback


def pitch_class(letter, accidental):
    base = NATURAL[letter.upper()]
    offset = 1 if accidental == "#" else -1 if accidental == "b" else 0
    return (base + offset) % 12


def parse_key(raw_key):
    value = (raw_key or "C").strip()

    if re.match(r"^none(?:\s|$)", value, re.IGNORECASE):
        return {}, "Cmaj"

    first = value.split()[0]
    match = re.match(r"^([A-Ga-g])([#b]?)(.*)$", first)
    if not match:
        raise TuneError(f"Invalid key: {raw_key}")

    original_letter, accidental, mode_text = match.groups()
    tonic_letter = original_letter.upper()
    mode_text = mode_text.lower()

    if not mode_text and original_letter.islower():
        mode_text = "min"

    if mode_text not in MODE_OFFSETS:
        raise TuneError(f"Unsupported mode in K:{raw_key}")

    tonic_pc = pitch_class(tonic_letter, accidental)
    relative_major_pc = (tonic_pc - MODE_OFFSETS[mode_text]) % 12
    _, signature_count = MAJOR_SIGNATURES[relative_major_pc]

    signature = {}
    if signature_count > 0:
        for letter in SHARP_ORDER[:signature_count]:
            signature[letter] = 1
    elif signature_count < 0:
        for letter in FLAT_ORDER[:-signature_count]:
            signature[letter] = -1

    suffix = MODE_SUFFIX.get(mode_text, "maj")
    return signature, tonic_letter + accidental + suffix


def is_clef_only_key(raw_key):
    return bool(re.match(
        r"^(?:clef\s*=\s*)?(?:treble|bass|alto|tenor|perc|percussion|none)(?:\s|$)",
        raw_key.strip(),
        re.IGNORECASE,
    ))


def clean_music_lines(lines):
    filtered = []
    inside_svg = False

    for line in lines:
        if re.match(r"^\s*%%beginsvg\b", line, re.IGNORECASE):
            inside_svg = True
            continue
        if re.match(r"^\s*%%endsvg\b", line, re.IGNORECASE):
            inside_svg = False
            continue
        if inside_svg:
            continue
        if re.match(r"^\s*%", line):
            continue
        if re.match(r"^\s*(?:[A-Za-z+]:|%%)", line):
            continue
        if re.match(r"^\s*(?:<{7,}|={7,}|>{7,}|\|{7,})(?:\s|$)", line):
            continue
        filtered.append(line)

    text = "\n".join(filtered)
    text = re.sub(r"</?br\s*/?>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r'"[^"]*"', "", text)
    text = re.sub(r"![^!]*!|\+[^+]*\+", "", text)
    text = re.sub(r"\{[^}]*\}", "", text)
    return text


def extract_music_body(block):
    lines = block.replace("\r", "").split("\n")
    first_voice = None

    for line in lines:
        match = re.match(r"^[ \t]*V[ \t]*:[ \t]*([^\s]+)", line, re.IGNORECASE)
        if match:
            first_voice = match.group(1)
            break

    if first_voice is None:
        return clean_music_lines(lines)

    active_voice = None
    selected = []

    for line in lines:
        voice = re.match(r"^[ \t]*V[ \t]*:[ \t]*([^\s]+)", line, re.IGNORECASE)
        if voice:
            active_voice = voice.group(1)
            continue
        if active_voice != first_voice:
            continue

        key = re.match(r"^[ \t]*K[ \t]*:[ \t]*(.*)$", line, re.IGNORECASE)
        selected.append(f"[K:{key.group(1).strip()}]" if key else line)

    return clean_music_lines(selected)


def expand_repeats(music, title):
    """Expandiert einfache ABC-Wiederholungen und häufige erste/zweite Schlüsse."""
    text = music.replace(":|:", ":||:")
    marker_re = re.compile(r"::|:\|[ \t]*[12]?|\|:[ \t]*[12]?|\|[ \t]*[12]?|\[\||\|\]|\|\|")
    max_passes = 200

    def is_open(marker):
        return bool(re.fullmatch(r"\|:[ \t]*[12]?", marker))

    def is_close(marker):
        return bool(re.fullmatch(r":\|[ \t]*[12]?", marker))

    for _ in range(max_passes):
        markers = [
            (match.group(0), match.start(), match.end())
            for match in marker_re.finditer(text)
        ]
        close_index = next(
            (i for i, marker in enumerate(markers) if is_close(marker[0])),
            -1,
        )

        if close_index >= 0:
            open_index = next(
                (
                    i for i in range(close_index - 1, -1, -1)
                    if is_open(markers[i][0])
                ),
                -1,
            )
            if open_index < 0:
                marker, start, end = markers[close_index]
                text = text[:start] + "|" + text[end:]
                continue
        else:
            open_index = next(
                (i for i in range(len(markers) - 1, -1, -1)
                 if is_open(markers[i][0])),
                -1,
            )
            if open_index < 0:
                return text

            _, start, end = markers[open_index]
            section = text[end:]
            if not section:
                raise TuneError(
                    f"{title}: repeat start has no music before tune end."
                )
            text = text[:start] + section + "|" + section
            continue

        _, open_start, open_end = markers[open_index]
        _, close_start, close_end = markers[close_index]

        first_ending_index = next(
            (
                i for i in range(open_index + 1, close_index)
                if re.fullmatch(r"\|[ \t]*1", markers[i][0])
            ),
            -1,
        )

        if first_ending_index >= 0:
            second_close_index = next(
                (
                    i for i in range(first_ending_index + 1, close_index + 1)
                    if re.fullmatch(r":\|[ \t]*2", markers[i][0])
                ),
                -1,
            )
            if second_close_index >= 0:
                _, first_start, first_end = markers[first_ending_index]
                _, second_start, second_end = markers[second_close_index]
                next_start = (
                    markers[second_close_index + 1][1]
                    if second_close_index + 1 < len(markers)
                    else len(text)
                )

                common = text[open_end:first_start]
                first_ending = text[first_end:second_start]
                second_ending = text[second_end:next_start]
                suffix = text[next_start:]
                text = (
                    text[:open_start]
                    + common + "|" + first_ending + "|"
                    + common + "|" + second_ending + suffix
                )
                continue

        section = text[open_end:close_start]
        if not section:
            raise TuneError(f"{title}: empty repeat section.")

        text = text[:open_start] + section + "|" + section + "|" + text[close_end:]

    raise TuneError(
        f"{title}: repeat expansion exceeded {max_passes} passes; "
        "check repeat barlines."
    )


def parse_note(token):
    match = NOTE_RE.fullmatch(token)
    if not match:
        return None

    accidental, letter, octave_marks, digits, slash = match.groups()
    upper = letter.upper()
    length_factor = int(digits) if digits else 1

    if slash:
        slash_count = slash.count("/")
        denominator_match = re.search(r"/(\d+)", slash)
        length_factor *= (
            1 / int(denominator_match.group(1))
            if denominator_match
            else 1 / (2 ** slash_count)
        )

    octave = 5 if letter.islower() else 4
    for mark in octave_marks:
        octave += 1 if mark == "'" else -1

    return {
        "letter": upper,
        "accidental": accidental or "",
        "length_factor": length_factor,
        "midi_base": 12 * (octave + 1) + NATURAL[upper],
        "octave": octave,
    }


def resolve_midi(note, signature, accidental_at_bar):
    key = f"{note['letter']}{note['octave']}"
    alteration = signature.get(note["letter"], 0)
    explicit = note["accidental"]

    if explicit == "^":
        alteration = 1
    elif explicit == "^^":
        alteration = 2
    elif explicit == "_":
        alteration = -1
    elif explicit == "__":
        alteration = -2
    elif explicit == "=":
        alteration = 0

    if explicit:
        accidental_at_bar[key] = alteration
    elif key in accidental_at_bar:
        alteration = accidental_at_bar[key]

    return note["midi_base"] + alteration


def parse_chord(token, signature, accidental_at_bar):
    match = re.match(r"^\[([^\]]+)\](\d*(?:/+\d*)?)-?$", token)
    if not match:
        return None

    note_tokens = re.findall(r"(?:\^{1,2}|_{1,2}|=)?[A-Ga-g][,']*", match.group(1))
    midis = []
    for note_token in note_tokens:
        note = parse_note(note_token)
        if note:
            midis.append(resolve_midi(note, signature, accidental_at_bar))

    if not midis:
        return None

    duration_note = parse_note("C" + (match.group(2) or ""))
    length_factor = duration_note["length_factor"] if duration_note else 1
    return max(midis), length_factor


def adjust_midi_range(events):
    low = min(event["midi"] for event in events)
    high = max(event["midi"] for event in events)
    minimum_octaves = math.ceil((MIDI_LOW - low) / 12)
    maximum_octaves = math.floor((MIDI_HIGH - high) / 12)
    warnings = []

    if minimum_octaves <= maximum_octaves:
        octaves = max(minimum_octaves, min(maximum_octaves, 0))
        if octaves:
            for event in events:
                event["midi"] += 12 * octaves
            warnings.append(
                f"Melody shifted {abs(octaves)} octave(s) "
                f"{'up' if octaves > 0 else 'down'}."
            )
        return warnings

    midpoint = (low + high) / 2
    global_octaves = round((71.5 - midpoint) / 12)
    if global_octaves:
        for event in events:
            event["midi"] += 12 * global_octaves

    adjusted = 0
    for event in events:
        while event["midi"] < MIDI_LOW:
            event["midi"] += 12
            adjusted += 1
        while event["midi"] > MIDI_HIGH:
            event["midi"] -= 12
            adjusted += 1

    if global_octaves:
        warnings.append(
            f"Melody globally shifted {abs(global_octaves)} octave(s) "
            f"{'up' if global_octaves > 0 else 'down'}."
        )
    if adjusted:
        warnings.append(
            f"{adjusted} individual note(s) additionally adjusted by octave "
            f"to fit MIDI {MIDI_LOW}–{MIDI_HIGH}."
        )
    return warnings


def count_measures(block):
    body = expand_repeats(extract_music_body(block), "Tune")
    body = re.sub(r"\[(?:K|M|L):[^\]]*\]", " ", body, flags=re.IGNORECASE)
    measures = re.split(r"::|:\|:|\|:|:\||\|\]|\[\||\|\||\|", body)
    note_re = re.compile(r"(?:\^{1,2}|_{1,2}|=)?[A-Ga-g][,']*(?:\d+)?(?:/+\d*)?")

    return sum(1 for measure in measures if note_re.search(measure))


def tokenize_music(body):
    return re.compile(
        r"\[K:[^\]]+\]|\[L:[^\]]+\]|\[M:[^\]]+\]"
        r"|\[[^\]]*\]\d*(?:/+\d*)?-?"
        r"|\|:|:\||:\|:|\|\]|\[\||\|\||\|"
        r"|\(\d+(?::\d+(?::\d+)?)?"
        r"|[<>]+"
        r"|(?:\^{1,2}|_{1,2}|=)?[A-Ga-g][,']*(?:\d+)?(?:/+\d*)?-?"
        r"|[zxZX]\d*(?:/+\d*)?"
    ).finditer(body)


def parse_tune(block):
    titles = [title for title in header_values(block, "T") if title]
    title = titles[0] if titles else "Untitled tune"
    meter = header_field(block, "M", "4/4")
    unit = parse_fraction(header_field(block, "L", ""), 1 / 8)
    raw_key = header_field(block, "K", "C")
    warnings = []

    if is_clef_only_key(raw_key):
        signature, mode = parse_key("C")
    else:
        try:
            signature, mode = parse_key(raw_key)
        except TuneError:
            signature, mode = parse_key("C")
            warnings.append(
                f"{title}: invalid key K:{raw_key}; using C major."
            )

    signature = dict(signature)
    accidental_at_bar = {}
    tuple_factor = 1.0
    tuple_notes_left = 0
    pending_broken = None
    last_rhythm = None
    events = []

    body = expand_repeats(extract_music_body(block), title)
    cursor = 0

    for match in tokenize_music(body):
        token = match.group(0)
        skipped = body[cursor:match.start()]
        if re.search(r"[><]", skipped):
            raise TuneError(f"{title}: could not parse broken-rhythm symbol.")
        cursor = match.end()

        inline_key = re.fullmatch(r"\[K:([^\]]+)\]", token, re.IGNORECASE)
        if inline_key:
            raw_inline = inline_key.group(1).strip()
            if not is_clef_only_key(raw_inline):
                try:
                    signature, _ = parse_key(raw_inline)
                    signature = dict(signature)
                    accidental_at_bar.clear()
                except TuneError:
                    warnings.append(f"{title}: ignored inline key K:{raw_inline}.")
            continue

        if re.match(r"^\[(?:L|M):", token, re.IGNORECASE):
            continue

        if token.startswith("[") and not re.fullmatch(
            r"\[[^\]]*\]\d*(?:/+\d*)?-?", token
        ):
            continue

        if token.startswith("|") or token.startswith(":"):
            if pending_broken:
                warnings.append(
                    f"{title}: broken-rhythm symbol before barline ignored."
                )
                pending_broken = None
            accidental_at_bar.clear()
            last_rhythm = None
            continue

        tuplet = re.fullmatch(r"\((\d+)(?::(\d+))?(?::(\d+))?", token)
        if tuplet:
            n = int(tuplet.group(1))
            in_time_of = int(tuplet.group(2) or (3 if n == 2 else 2 if n in (3, 4) else n - 1))
            tuple_notes_left = int(tuplet.group(3) or n)
            if n > 0 and in_time_of > 0 and tuple_notes_left > 0:
                tuple_factor = in_time_of / n
            else:
                tuple_factor = 1
                tuple_notes_left = 0
                warnings.append(f"{title}: invalid tuplet {token} ignored.")
            continue

        if re.fullmatch(r"[<>]+", token):
            if pending_broken:
                raise TuneError(
                    f"{title}: consecutive broken-rhythm groups are not supported."
                )
            if last_rhythm is None:
                warnings.append(
                    f"{title}: leading broken-rhythm symbol {token} ignored."
                )
                continue
            pending_broken = (token[0], len(token))
            continue

        note = parse_note(token)
        midi = None

        if note is None and token.startswith("["):
            chord = parse_chord(token, signature, accidental_at_bar)
            if chord:
                midi, length_factor = chord
                note = {"length_factor": length_factor}

        if note is None:
            rest_match = re.fullmatch(r"[zxZX](\d+)?(/+\d*)?", token)
            if rest_match:
                rest_note = parse_note(
                    "C" + (rest_match.group(1) or "") + (rest_match.group(2) or "")
                )
                duration = unit * rest_note["length_factor"] * 8 * tuple_factor

                if pending_broken and last_rhythm is not None:
                    direction, count = pending_broken
                    fraction = 1 - 1 / (2 ** count)
                    if direction == ">":
                        transfer = duration * fraction
                        if last_rhythm[0] == "note":
                            events[last_rhythm[1]]["duration"] += transfer
                        else:
                            last_rhythm[1] += transfer
                        duration -= transfer
                    else:
                        previous_duration = (
                            events[last_rhythm[1]]["duration"]
                            if last_rhythm[0] == "note"
                            else last_rhythm[1]
                        )
                        transfer = previous_duration * fraction
                        if last_rhythm[0] == "note":
                            events[last_rhythm[1]]["duration"] -= transfer
                        else:
                            last_rhythm[1] -= transfer
                        duration += transfer
                    pending_broken = None

                last_rhythm = ("rest", duration)

            if tuple_notes_left > 0:
                tuple_notes_left -= 1
                if tuple_notes_left == 0:
                    tuple_factor = 1
            continue

        if note["length_factor"] <= 0:
            if tuple_notes_left > 0:
                tuple_notes_left -= 1
                if tuple_notes_left == 0:
                    tuple_factor = 1
            continue

        if midi is None:
            midi = resolve_midi(note, signature, accidental_at_bar)

        duration = unit * note["length_factor"] * 8 * tuple_factor

        if pending_broken and last_rhythm is not None:
            direction, count = pending_broken
            fraction = 1 - 1 / (2 ** count)
            if direction == ">":
                transfer = duration * fraction
                if last_rhythm[0] == "note":
                    events[last_rhythm[1]]["duration"] += transfer
                else:
                    last_rhythm[1] += transfer
                duration -= transfer
            else:
                previous_duration = (
                    events[last_rhythm[1]]["duration"]
                    if last_rhythm[0] == "note"
                    else last_rhythm[1]
                )
                transfer = previous_duration * fraction
                if last_rhythm[0] == "note":
                    events[last_rhythm[1]]["duration"] -= transfer
                else:
                    last_rhythm[1] -= transfer
                duration += transfer
            pending_broken = None

        if duration <= 0:
            raise TuneError(f"{title}: invalid note duration after broken rhythm.")

        events.append({"midi": midi, "duration": duration})
        last_rhythm = ("note", len(events) - 1)

        if tuple_notes_left > 0:
            tuple_notes_left -= 1
            if tuple_notes_left == 0:
                tuple_factor = 1

    if re.search(r"[><]", body[cursor:]):
        raise TuneError(f"{title}: could not parse broken-rhythm symbol.")

    if not events:
        raise NoMelodyNotesError(f"{title}: no melody notes detected.")

    warnings.extend(adjust_midi_range(events))

    contour = []
    for event in events:
        index = event["midi"] - MIDI_LOW
        if not 0 <= index < len(CONTOUR_CHARS):
            raise TuneError(f"{title}: MIDI note outside contour range.")
        quavers = max(1, round(event["duration"]))
        contour.append(CONTOUR_CHARS[index] * quavers)

    return {
        "title": title,
        "titles": titles or [title],
        "meter": meter,
        "mode": mode,
        "contour": "".join(contour),
        "warnings": warnings,
    }


def is_placeholder_title(title):
    return bool(re.match(
        r"^untitled(?:\s+tune)?(?:[\s-]*\d+)?$",
        (title or "").strip(),
        re.IGNORECASE,
    ))


def load_existing_index(path):
    if not path.exists():
        return {"settings": {}, "aliases": {}}

    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Kann vorhandene JSON-Datei nicht lesen: {error}") from error

    if not isinstance(parsed, dict):
        raise ValueError("Die vorhandene JSON-Datei muss ein JSON-Objekt enthalten.")

    settings = parsed.get("settings", {})
    aliases = parsed.get("aliases", {})
    if not isinstance(settings, dict):
        raise ValueError('Das Feld "settings" muss ein Objekt sein.')
    if not isinstance(aliases, dict):
        raise ValueError('Das Feld "aliases" muss ein Objekt sein.')

    return {"settings": settings, "aliases": aliases}


def build_index(base_index, sources, dance):
    old_settings = base_index.get("settings", {})
    old_aliases = base_index.get("aliases", {})
    removed_fields = {"index", "tunebook", "group", "settuneindex"}

    settings = {}
    for link_index, entry in old_settings.items():
        if not str(link_index).strip() or not isinstance(entry, dict):
            continue
        if any(field in entry for field in removed_fields):
            continue
        settings[link_index] = dict(entry)

    retained_ids = {
        entry.get("tune_id")
        for entry in settings.values()
        if isinstance(entry, dict) and entry.get("tune_id")
    }
    aliases = {
        tune_id: names
        for tune_id, names in old_aliases.items()
        if tune_id in retained_ids
    }

    report = []
    processed_titles = {}

    for source in sources:
        for block in split_tunes(source["text"]):
            link_index = header_field(block, "I").strip()
            if not link_index:
                report.append(
                    f"SKIPPED {source['name']}: no link index found in an I: field."
                )
                continue

            try:
                tune = parse_tune(block)
                measure_count = count_measures(block)

                if measure_count < 4:
                    report.append(
                        f"SKIPPED I:{link_index}: only {measure_count} measure(s); "
                        "at least 4 required."
                    )
                    continue

                prior_title = processed_titles.get(link_index)
                if (
                    prior_title
                    and not is_placeholder_title(prior_title)
                    and is_placeholder_title(tune["title"])
                ):
                    report.append(
                        f'SKIPPED I:{link_index}: untitled duplicate block; '
                        f'kept earlier titled tune "{prior_title}".'
                    )
                    continue

                previous = settings.get(link_index)
                if isinstance(previous, dict) and previous.get("tune_id"):
                    aliases.pop(previous["tune_id"], None)

                base_id = slugify(tune["title"])
                tune_id = base_id
                suffix = 2

                used_ids = {
                    entry.get("tune_id")
                    for key, entry in settings.items()
                    if key != link_index and isinstance(entry, dict)
                    and entry.get("tune_id")
                }
                while tune_id in used_ids:
                    tune_id = f"{base_id}-{suffix}"
                    suffix += 1

                settings[link_index] = {
                    "tune_id": tune_id,
                    "meter": tune["meter"],
                    "mode": tune["mode"],
                    "dance": dance,
                    "contour": tune["contour"],
                }
                aliases[tune_id] = list(dict.fromkeys(tune["titles"]))
                processed_titles[link_index] = tune["title"]
                report.append(f"OK I:{link_index} -> {tune_id}")

                for warning in tune["warnings"]:
                    report.append(f"WARNING {tune_id}: {warning}")

            except NoMelodyNotesError as error:
                report.append(f"SKIPPED I:{link_index}: {error}")
            except Exception as error:
                report.append(f"ERROR I:{link_index}: {error}")

    return {"settings": settings, "aliases": aliases}, report


def main():
    parser = argparse.ArgumentParser(
        description="Erzeugt FolkFriend-JSON-Dateien aus einer ABC-Datei."
    )
    parser.add_argument("abc_file", type=Path, help="Eingabe-ABC-Datei")
    parser.add_argument(
        "--dance",
        default="",
        help="Optionale Tanzkategorie für neue Tunes, z. B. Waltz.",
    )
    args = parser.parse_args()

    abc_path = args.abc_file.expanduser().resolve()
    if not abc_path.is_file():
        parser.error(f"ABC-Datei nicht gefunden: {abc_path}")

    output_dir = abc_path.parent
    json_path = output_dir / "folkfriend-non-user-data.json"
    meta_path = output_dir / "nud-meta.json"

    try:
        abc_text = abc_path.read_text(encoding="utf-8-sig", errors="replace")
        base_index = load_existing_index(json_path)
        index, report = build_index(
            base_index,
            [{"text": abc_text, "name": abc_path.name}],
            args.dance.strip(),
        )

        json_path.write_text(
            json.dumps(index, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        meta_path.write_text(
            json.dumps({"v": timestamp}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    except (OSError, ValueError) as error:
        print(f"Fehler: {error}", file=sys.stderr)
        return 1

    print(f"ABC-Datei: {abc_path}")
    print(f"JSON-Datei: {json_path}")
    print(f"Metadaten-Datei: {meta_path}")
    print()

    for line in report:
        print(line)

    success_count = sum(line.startswith("OK ") for line in report)
    error_count = sum(line.startswith("ERROR ") for line in report)
    skipped_count = sum(line.startswith("SKIPPED ") for line in report)
    print()
    print(
        f"Erfolgreiche Tunes: {success_count}; "
        f"Fehler: {error_count}; übersprungen: {skipped_count}"
    )
    return 1 if error_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
