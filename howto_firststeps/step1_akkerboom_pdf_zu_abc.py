#!/usr/bin/env python3
"""Erzeugt fehlende Akkerboom-ABC-Dateien und aktualisiert die Sammeldatei.

Für jeden Noteneintrag der Website wird geprüft, ob die ABC-Datei mit dem
Website-Index vorhanden ist, z. B. A-1.abc oder B-2.abc.

Fehlende ABC-Dateien werden über PDF → Audiveris/MusicXML → xml2abc erzeugt.
Nach jedem normalen Durchlauf wird akkerboom.abc aus den vorhandenen
Einzel-ABC-Dateien neu zusammengestellt – unabhängig davon, ob in diesem
Durchlauf neue ABC-Dateien erzeugt wurden.

Die Sammeldatei liegt zwei Verzeichnisebenen oberhalb von abc/.
Nicht gelistete alte Dateien wie I-72.abc werden nicht aufgenommen.

Benötigt im selben Verzeichnis:
  - pdf_midi_auswertung.py
"""

import argparse
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlsplit
from urllib.request import Request, urlopen

import pdf_midi_auswertung as pipeline


PAGE_URL = "https://lag-tanz-sh.de/akkerboom/inhalt.htm"
USER_AGENT = "Mozilla/5.0 (compatible; AkkerboomABC/1.0)"


class FrameParser(HTMLParser):
    """Sammelt Frame- und Iframe-Adressen."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sources = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"frame", "iframe"}:
            src = dict(attrs).get("src")
            if src:
                self.sources.append(src.strip())


class TableParser(HTMLParser):
    """Sammelt Tabellenzeilen mit Zelltext und Links."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row_cells = []
        self.current_cell = None
        self.cell_depth = 0
        self.in_anchor = False
        self.anchor_text = []
        self.anchor_href = ""

    def _finish_cell(self):
        if self.current_cell is None:
            return

        self.current_cell["text"] = " ".join(
            " ".join(self.current_cell["text"]).split()
        )
        self.row_cells.append(self.current_cell)
        self.current_cell = None
        self.cell_depth = 0

    def _finish_row(self):
        self._finish_cell()
        if self.row_cells:
            self.rows.append(self.row_cells)
        self.row_cells = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attributes = dict(attrs)

        if tag == "tr":
            if self.row_cells or self.current_cell is not None:
                self._finish_row()

        elif tag in {"td", "th"}:
            if self.current_cell is None:
                self.current_cell = {"text": [], "links": []}
                self.cell_depth = 1
            else:
                self.cell_depth += 1

        elif tag == "a" and self.current_cell is not None:
            self.in_anchor = True
            self.anchor_text = []
            self.anchor_href = attributes.get("href", "")

    def handle_data(self, data):
        if self.current_cell is not None:
            self.current_cell["text"].append(data)
        if self.in_anchor:
            self.anchor_text.append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()

        if tag == "a" and self.in_anchor:
            if self.current_cell is not None:
                self.current_cell["links"].append({
                    "text": " ".join(" ".join(self.anchor_text).split()),
                    "href": self.anchor_href,
                })
            self.in_anchor = False
            self.anchor_text = []
            self.anchor_href = ""

        elif tag in {"td", "th"} and self.current_cell is not None:
            self.cell_depth -= 1
            if self.cell_depth <= 0:
                self._finish_cell()

        elif tag == "tr":
            self._finish_row()

    def close(self):
        super().close()
        if self.row_cells or self.current_cell is not None:
            self._finish_row()


def fetch_page(url):
    """Lädt HTML und versucht die Zeichensatzkodierung zu erkennen."""
    request = Request(url, headers={"User-Agent": USER_AGENT})

    with urlopen(request, timeout=90) as response:
        content = response.read()
        final_url = response.geturl()
        header_charset = response.headers.get_content_charset()

    meta_match = re.search(
        br"<meta[^>]+charset\s*=\s*['\"]?\s*([a-zA-Z0-9._-]+)",
        content[:8192],
        flags=re.IGNORECASE,
    )
    meta_charset = (
        meta_match.group(1).decode("ascii", errors="ignore")
        if meta_match
        else None
    )

    candidates = [
        "utf-8-sig" if content.startswith(b"\xef\xbb\xbf") else None,
        header_charset,
        meta_charset,
        "utf-8",
        "cp1252",
        "iso-8859-1",
    ]

    tried = set()
    for charset in candidates:
        if not charset or charset.lower() in tried:
            continue
        tried.add(charset.lower())

        try:
            return content.decode(charset, errors="strict"), final_url
        except (UnicodeDecodeError, LookupError):
            continue

    return content.decode("cp1252", errors="replace"), final_url


def find_frame_pages(start_url, max_depth=5):
    """Lädt die Startseite sowie ihre Frames und verschachtelten Frames."""
    pending = [(start_url, 0)]
    visited = set()
    pages = []

    while pending:
        url, depth = pending.pop(0)
        if url in visited or depth > max_depth:
            continue

        visited.add(url)

        try:
            html, final_url = fetch_page(url)
        except Exception as error:
            print(
                f"[WARNUNG] Seite nicht abrufbar: {url} ({error})",
                file=sys.stderr,
            )
            continue

        if final_url not in visited:
            visited.add(final_url)

        pages.append((html, final_url))

        if depth >= max_depth:
            continue

        parser = FrameParser()
        parser.feed(html)
        parser.close()

        for source in parser.sources:
            frame_url = urljoin(final_url, source)
            if frame_url not in visited:
                pending.append((frame_url, depth + 1))

    return pages


def is_pdf_url(url):
    """Prüft auf .pdf im URL-Pfad oder in einem Query-Parameter."""
    parts = urlsplit(url)

    if unquote(parts.path).casefold().endswith(".pdf"):
        return True

    for values in parse_qs(parts.query).values():
        for value in values:
            if unquote(value).casefold().endswith(".pdf"):
                return True

    return False


def pdf_filename(url):
    """Ermittelt den PDF-Dateinamen aus URL-Pfad oder Query-Parameter."""
    parts = urlsplit(url)
    name = Path(unquote(parts.path)).name

    if name.casefold().endswith(".pdf"):
        return name

    for values in parse_qs(parts.query).values():
        for value in values:
            decoded = unquote(value)
            if decoded.casefold().endswith(".pdf"):
                return Path(decoded).name

    return name or "noten.pdf"


def clean_text(text):
    """Normalisiert Zelltext einschließlich geschützter Leerzeichen."""
    return " ".join(text.replace("\xa0", " ").split()).strip()


def clean_website_index(text):
    """Prüft und bereinigt den Website-Index für die ABC-Datei."""
    value = clean_text(text)

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value):
        return ""
    if value in {".", ".."}:
        return ""

    return value


def find_website_index_and_title(row, noten_cell_index):
    """Liest Index und Titel relativ zur Noten-Zelle aus."""
    index_cell_index = noten_cell_index - 4
    title_cell_index = noten_cell_index - 3

    website_index = ""
    title = ""

    if 0 <= index_cell_index < len(row):
        website_index = clean_website_index(
            row[index_cell_index]["text"]
        )
    if 0 <= title_cell_index < len(row):
        title = clean_text(row[title_cell_index]["text"])

    return website_index, title


def collect_noten_records(start_url):
    """Sammelt Noten-PDFs samt Website-Index und Titel."""
    records = []
    seen_urls = set()
    seen_indices = {}

    for html, page_url in find_frame_pages(start_url):
        parser = TableParser()
        parser.feed(html)
        parser.close()

        for row in parser.rows:
            for cell_index, cell in enumerate(row):
                for link in cell["links"]:
                    href = link.get("href", "").strip()
                    label = link.get("text", "").strip().casefold()

                    if not href or label != "noten":
                        continue

                    pdf_url = urljoin(page_url, href)
                    if not is_pdf_url(pdf_url) or pdf_url in seen_urls:
                        continue

                    website_index, title = find_website_index_and_title(
                        row, cell_index
                    )
                    filename = pdf_filename(pdf_url)

                    if not website_index:
                        print(
                            "[WARNUNG] Website-Index nicht erkannt; "
                            f"Eintrag ausgelassen: {filename}",
                            file=sys.stderr,
                        )
                        continue

                    index_key = website_index.casefold()
                    if index_key in seen_indices:
                        print(
                            f"[WARNUNG] Website-Index {website_index} "
                            "ist doppelt vorhanden; Eintrag ausgelassen.",
                            file=sys.stderr,
                        )
                        continue

                    if not title:
                        title = Path(filename).stem

                    records.append({
                        "website_index": website_index,
                        "title": title,
                        "filename": filename,
                        "url": pdf_url,
                    })
                    seen_urls.add(pdf_url)
                    seen_indices[index_key] = pdf_url

    return records


def is_valid_pdf(path):
    """Prüft, ob eine Datei existiert und mit der PDF-Signatur beginnt."""
    if not path.is_file():
        return False

    try:
        with path.open("rb") as file_obj:
            return file_obj.read(4) == b"%PDF"
    except OSError:
        return False


def download_pdf(url, destination):
    """Lädt eine PDF herunter und prüft ihre Signatur."""
    request = Request(url, headers={"User-Agent": USER_AGENT})

    with urlopen(request, timeout=120) as response:
        content = response.read()

    if not content.startswith(b"%PDF"):
        raise RuntimeError(
            f"Der Link lieferte keine gültige PDF-Datei: {url}"
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = destination.with_name(destination.name + ".part")

    try:
        temporary_path.write_bytes(content)
        temporary_path.replace(destination)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def ensure_pdf(record, pdf_root):
    """Verwendet ein vorhandenes gültiges PDF oder lädt es herunter."""
    pdf_path = pdf_root / record["website_index"] / record["filename"]

    if is_valid_pdf(pdf_path):
        print(f"  PDF bereits vorhanden: {pdf_path}")
        return pdf_path

    print(f"  Lade PDF herunter: {record['url']}")
    download_pdf(record["url"], pdf_path)
    return pdf_path


def make_abc_metadata(record):
    """Erzeugt die ABC-Kopffelder."""
    return [
        f"I:{record['filename']}",
        f"T:{record['website_index']} {record['title']}",
    ]


def replace_abc_metadata(abc_text, record):
    """Setzt I: und T: passend zur Website und bewahrt übrige ABC-Zeilen."""
    metadata = make_abc_metadata(record)
    output = []
    found_i = False
    found_t = False
    found_x = False

    for line in abc_text.splitlines():
        if re.match(r"^\s*I\s*:", line):
            if not found_i:
                output.append(metadata[0])
                found_i = True
            continue

        if re.match(r"^\s*T\s*:", line):
            if not found_t:
                output.append(metadata[1])
                found_t = True
            continue

        output.append(line)

        if not found_x and re.match(r"^\s*X\s*:", line):
            found_x = True
            if not found_i:
                output.append(metadata[0])
                found_i = True
            if not found_t:
                output.append(metadata[1])
                found_t = True

    if not found_x:
        output = ["X:1", *metadata, *output]
    else:
        if not found_i:
            output.append(metadata[0])
        if not found_t:
            output.append(metadata[1])

    return "\n".join(output).rstrip() + "\n"


def convert_missing_record(record, args):
    """Konvertiert ein fehlendes Website-Stück zu ABC."""
    index = record["website_index"]
    work_dir = args.work_dir / index
    work_dir.mkdir(parents=True, exist_ok=True)

    pdf_path = ensure_pdf(record, args.pdf_dir)

    audiveris_dir, audiveris_log = pipeline.run_audiveris(
        pdf_path, work_dir, args.audiveris
    )
    xml_path, xml_source = pipeline.extract_musicxml(
        audiveris_dir, work_dir
    )
    abc_text, xml2abc_log = pipeline.run_xml2abc(
        xml_path, work_dir, args.xml2abc
    )

    if not abc_text or not abc_text.strip():
        raise RuntimeError("xml2abc lieferte eine leere ABC-Datei.")

    abc_text = replace_abc_metadata(abc_text, record)
    output_path = args.abc_dir / f"{index}.abc"
    pipeline.write_text(output_path, abc_text)

    return {
        "abc_path": output_path,
        "pdf_path": pdf_path,
        "abc_text": abc_text,
        "audiveris_log": audiveris_log,
        "xml_source": xml_source,
        "xml2abc_log": xml2abc_log,
    }


def write_aggregate_abc(records, abc_dir):
    """Fügt vorhandene Website-ABCs in Website-Reihenfolge zusammen."""
    blocks = []
    missing = []

    for record in records:
        abc_path = abc_dir / f"{record['website_index']}.abc"

        if not abc_path.is_file():
            missing.append(abc_path.name)
            continue

        try:
            text = abc_path.read_text(
                encoding="utf-8-sig",
                errors="replace",
            ).strip()
        except OSError as error:
            print(
                f"[WARNUNG] Kann {abc_path} nicht lesen: {error}",
                file=sys.stderr,
            )
            missing.append(abc_path.name)
            continue

        if text:
            blocks.append(text)
        else:
            print(
                f"[WARNUNG] Leere ABC-Datei wird ausgelassen: {abc_path}",
                file=sys.stderr,
            )
            missing.append(abc_path.name)

    if not blocks:
        raise RuntimeError(
            "Keine lesbaren ABC-Dateien für die Sammeldatei gefunden."
        )

    # abc_dir/../../akkerboom.abc
    aggregate_path = abc_dir.parent.parent / "akkerboom.abc"
    aggregate_text = "\n\n".join(blocks) + "\n"
    pipeline.write_text(aggregate_path, aggregate_text)

    print(
        f"[SAMMELDATEI] {aggregate_path} "
        f"({len(blocks)} ABC-Stücke, getrennt durch Leerzeilen)"
    )

    if missing:
        print(
            "[HINWEIS] Nicht in der Sammeldatei enthalten: "
            + ", ".join(missing),
            file=sys.stderr,
        )

    return aggregate_path


def main():
    script_dir = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(
        description=(
            "Prüft Website-Indizes, erzeugt fehlende ABC-Dateien "
            "und schreibt die Sammeldatei."
        )
    )
    parser.add_argument(
        "--page",
        default=PAGE_URL,
        help="URL der Akkerboom-Inhaltsseite.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=script_dir / "akkerboom_ausgabe",
        help="Ausgabeverzeichnis mit abc/, pdf/ und arbeit/.",
    )
    parser.add_argument(
        "--audiveris",
        type=Path,
        default=pipeline.DEFAULT_AUDIVERIS,
        help="Pfad zur Audiveris-Anwendung.",
    )
    parser.add_argument(
        "--xml2abc",
        type=Path,
        default=pipeline.DEFAULT_XML2ABC,
        help="Pfad zu xml2abc.py.",
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="Website-Indizes und ABC-Status anzeigen, nichts verändern.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Auch vorhandene ABC-Dateien neu konvertieren.",
    )
    args = parser.parse_args()

    args.output_dir = args.output_dir.expanduser().resolve()
    args.abc_dir = args.output_dir / "abc"
    args.pdf_dir = args.output_dir / "pdf"
    args.work_dir = args.output_dir / "arbeit"
    args.audiveris = args.audiveris.expanduser().resolve()
    args.xml2abc = args.xml2abc.expanduser().resolve()

    try:
        records = collect_noten_records(args.page)
    except Exception as error:
        print(
            f"[FEHLER] Website-Liste konnte nicht gelesen werden: {error}",
            file=sys.stderr,
        )
        return 1

    if not records:
        print(
            "[FEHLER] Keine Noten-PDF-Einträge mit Website-Index gefunden.",
            file=sys.stderr,
        )
        return 1

    args.abc_dir.mkdir(parents=True, exist_ok=True)

    missing_records = []
    for record in records:
        abc_path = args.abc_dir / f"{record['website_index']}.abc"

        if (
            args.force
            or not abc_path.is_file()
            or abc_path.stat().st_size == 0
        ):
            missing_records.append(record)

    print(f"Website-Einträge gefunden: {len(records)}")
    print(
        "ABC-Dateien fehlen/werden neu erstellt: "
        f"{len(missing_records)}"
    )

    if args.list_only:
        missing_indices = {
            record["website_index"].casefold()
            for record in missing_records
        }

        for record in records:
            status = (
                "NEU/KONVERTIEREN"
                if record["website_index"].casefold() in missing_indices
                else "VORHANDEN"
            )
            print(
                f"{status}\t{record['website_index']}.abc\t"
                f"{record['title']}\t{record['filename']}"
            )
        return 0

    # Audiveris und xml2abc werden nur benötigt, wenn etwas konvertiert wird.
    if missing_records:
        if not args.audiveris.is_file():
            parser.error(f"Audiveris nicht gefunden: {args.audiveris}")
        if not args.xml2abc.is_file():
            parser.error(f"xml2abc.py nicht gefunden: {args.xml2abc}")

        args.pdf_dir.mkdir(parents=True, exist_ok=True)
        args.work_dir.mkdir(parents=True, exist_ok=True)

    failures = 0
    newly_generated = 0

    for number, record in enumerate(missing_records, start=1):
        print(
            f"\n[{number}/{len(missing_records)}] "
            f"{record['website_index']} — {record['title']}",
            flush=True,
        )

        try:
            result = convert_missing_record(record, args)
            newly_generated += 1

            print(f"  Gespeichert: {result['abc_path']}")
            print(f"  PDF:         {result['pdf_path']}")
            print(f"  MusicXML:    {result['xml_source']}")
            print(f"  Audiveris-Log: {result['audiveris_log']}")
            print(f"  xml2abc-Log:   {result['xml2abc_log']}")
            print("\n--- Erzeugtes ABC ---")
            print(result["abc_text"].rstrip())
            print("--- Ende ABC ---")

        except Exception as error:
            failures += 1
            print(
                f"[FEHLER] {record['website_index']}: {error}",
                file=sys.stderr,
            )

    if newly_generated:
        print(f"\nNeu erzeugte ABC-Dateien: {newly_generated}")
    else:
        print("\nKeine ABC-Dateien neu erzeugt.")

    # Immer nach den Konvertierungen zusammenstellen, auch wenn keine
    # ABC-Dateien neu erzeugt wurden.
    try:
        write_aggregate_abc(records, args.abc_dir)
    except Exception as error:
        failures += 1
        print(
            f"[FEHLER] Sammeldatei konnte nicht geschrieben werden: {error}",
            file=sys.stderr,
        )

    print(f"Fehler: {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
