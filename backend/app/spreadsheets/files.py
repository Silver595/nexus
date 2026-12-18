"""Bounded spreadsheet parsing and safe generation."""

import csv
import io
import re
import zlib
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import PurePosixPath
from tempfile import TemporaryFile
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import iterparse
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

MAX_ROWS = 10_000
MAX_COLUMNS = 48
MAX_HEADER = 100
MAX_SHEETS = 12
MAX_CELLS = 500_000
MAX_EXPANDED = 64 * 1024 * 1024
MAX_TEXT = 4096
OLE = bytes.fromhex("d0cf11e0a1b11ae1")
SHEET_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class SpreadsheetError(ValueError):
    pass


@dataclass(frozen=True)
class Cell:
    value: str | int | float | bool | date | None
    number_format: str | None = None
    unsupported: bool = False
    formula: bool = False

    def display(self):
        if self.unsupported:
            return "[formula or cell error]"
        return self.value


def verify_workbook(file):
    with ZipFile(file) as archive:
        members = archive.infolist()
        names = {member.filename for member in members}
        if len(members) > 250 or len(members) != len(names):
            raise SpreadsheetError(
                "Workbook contains too many parts or duplicate part names."
            )
        if not {"[Content_Types].xml", "_rels/.rels"}.issubset(names):
            raise SpreadsheetError("The file is not an XLSX workbook.")
        if sum(part.file_size for part in members) > MAX_EXPANDED:
            raise SpreadsheetError("The expanded workbook exceeds 64 MiB.")
        cells = 0
        sheet_rows = 0
        row_cells = 0
        worksheets = 0
        for member in members:
            name = member.filename
            path = PurePosixPath(name)
            lower = name.lower()
            if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
                raise SpreadsheetError("Workbook contains an invalid part path.")
            if member.flag_bits & 1:
                raise SpreadsheetError(
                    "Encrypted workbooks are unsupported. Save an unencrypted XLSX copy."
                )
            if any(
                part in lower
                for part in ("vbaproject", "/embeddings/", "/activex/", "/macrosheets/")
            ):
                raise SpreadsheetError(
                    "Workbooks with macros or embedded objects are unsupported."
                )
            if not lower.endswith((".xml", ".rels", ".vml")):
                if (
                    lower.startswith("xl/media/")
                    or lower.startswith("docprops/thumbnail.")
                ) and lower.endswith(
                    (
                        ".png",
                        ".jpeg",
                        ".jpg",
                        ".gif",
                        ".bmp",
                        ".tif",
                        ".tiff",
                        ".emf",
                        ".wmf",
                    )
                ):
                    continue
                if lower.startswith("xl/printersettings/") and lower.endswith(".bin"):
                    continue
                raise SpreadsheetError("Workbook contains unsupported package parts.")
            # Bound expensive eager OpenPyXL tables and verify coordinates independently of dimensions.
            if (
                lower.endswith(("sharedstrings.xml", "styles.xml"))
                and member.file_size > 12 * 1024 * 1024
            ):
                raise SpreadsheetError(
                    "Workbook text or styles exceed the processing limit."
                )
            with archive.open(member) as xml:
                stack = []
                for event, element in iterparse(
                    xml, events=("start", "end"), forbid_dtd=True
                ):
                    if event == "start":
                        stack.append(element)
                        if len(stack) > 64:
                            raise SpreadsheetError("Workbook XML is nested too deeply.")
                        if element.tag == SHEET_NS + "worksheet":
                            worksheets += 1
                            sheet_rows = 0
                            if worksheets > MAX_SHEETS:
                                raise SpreadsheetError(
                                    f"A workbook can have at most {MAX_SHEETS} worksheets."
                                )
                        if element.tag == SHEET_NS + "row":
                            index = int(element.get("r") or sheet_rows + 1)
                            if not sheet_rows < index <= MAX_ROWS + MAX_HEADER:
                                raise SpreadsheetError(
                                    "Workbook exceeds the row limit or contains invalid row coordinates."
                                )
                            sheet_rows = index
                            row_cells = 0
                        if element.tag == SHEET_NS + "c":
                            cells += 1
                            row_cells += 1
                            if row_cells > MAX_COLUMNS:
                                raise SpreadsheetError(
                                    "Workbook exceeds the column limit."
                                )
                            ref = re.fullmatch(
                                r"([A-Z]{1,3})[1-9][0-9]{0,5}", element.get("r") or "A1"
                            )
                            if (
                                not ref
                                or column_index_from_string(ref[1]) > MAX_COLUMNS
                                or cells > MAX_CELLS
                            ):
                                raise SpreadsheetError(
                                    "Workbook exceeds the column or cell limit."
                                )
                        if element.tag.endswith("}Override"):
                            mime = element.get("ContentType", "").lower()
                            if any(
                                kind in mime
                                for kind in (
                                    "worksheet",
                                    "sharedstrings",
                                    "spreadsheetml",
                                    "package.relationships",
                                )
                            ):
                                if (
                                    not element.get("PartName", "")
                                    .lower()
                                    .endswith((".xml", ".rels"))
                                ):
                                    raise SpreadsheetError(
                                        "Workbook data must use XML parts."
                                    )
                            if "macroenabled" in mime or "vba" in mime:
                                raise SpreadsheetError(
                                    "Macro-enabled workbooks are unsupported."
                                )
                        if element.tag.endswith("}Relationship"):
                            kind = element.get("Type", "").rsplit("/", 1)[-1].lower()
                            if kind in {
                                "officedocument",
                                "worksheet",
                                "chartsheet",
                                "sharedstrings",
                                "styles",
                            }:
                                if (
                                    not element.get("Target", "")
                                    .lower()
                                    .endswith(".xml")
                                ):
                                    raise SpreadsheetError(
                                        "Workbook data must use XML parts."
                                    )
                            if (
                                element.get("TargetMode") == "External"
                                and kind != "hyperlink"
                            ):
                                raise SpreadsheetError(
                                    "Workbook contains external data links."
                                )
                    else:
                        stack.pop()
                        if (
                            element.tag in (SHEET_NS + "t", SHEET_NS + "v")
                            and len(element.text or "") > MAX_TEXT
                        ):
                            raise SpreadsheetError(
                                f"Workbook cells are limited to {MAX_TEXT} characters."
                            )
                        element.clear()
                        if stack:
                            stack[-1].remove(element)


PARSER_ERRORS = (
    AttributeError,
    BadZipFile,
    csv.Error,
    DefusedXmlException,
    EOFError,
    IndexError,
    InvalidFileException,
    KeyError,
    NotImplementedError,
    OSError,
    OverflowError,
    ParseError,
    RuntimeError,
    TypeError,
    UnicodeError,
    ValueError,
    zlib.error,
)


@contextmanager
def spreadsheet(file, filename, *, verify=False, cached=False):
    file.seek(0)
    signature = file.read(8)
    file.seek(0)
    extension = PurePosixPath(filename).suffix.lower()
    if extension not in (".xlsx", ".csv") or signature == OLE:
        raise SpreadsheetError(
            "Use an unencrypted XLSX or UTF-8 CSV file. Legacy XLS and macro files are unsupported."
        )
    try:
        if extension == ".xlsx":
            if not signature.startswith(b"PK\x03\x04"):
                raise SpreadsheetError("The file does not have an XLSX signature.")
            if verify:
                verify_workbook(file)
                file.seek(0)
            workbook = load_workbook(
                file, read_only=True, data_only=cached, keep_links=False
            )
            try:
                if not workbook.worksheets or len(workbook.worksheets) > MAX_SHEETS:
                    raise SpreadsheetError(
                        "Workbook has no data worksheets or exceeds the worksheet limit."
                    )
                yield {sheet.title: sheet for sheet in workbook.worksheets}
            finally:
                workbook.close()
        else:
            if b"\x00" in signature or signature.startswith(b"PK\x03\x04"):
                raise SpreadsheetError("CSV uploads must be UTF-8 text.")
            stream = io.TextIOWrapper(file, encoding="utf-8-sig", newline="")
            try:
                yield {"CSV": stream}
            finally:
                stream.detach()
    except SpreadsheetError:
        raise
    except PARSER_ERRORS:
        raise SpreadsheetError(
            "Could not read the spreadsheet. Check its format and save a fresh copy."
        ) from None


def csv_delimiter(sample):
    allowed = ",;\t|"
    try:
        return csv.Sniffer().sniff(sample, delimiters=allowed).delimiter
    except csv.Error:

        def score(delimiter):
            widths = Counter(
                len(record)
                for record in csv.reader(io.StringIO(sample), delimiter=delimiter)
                if 1 < len(record) <= MAX_COLUMNS
            )
            return max(widths.values(), default=0), sum(widths.values())

        return max(allowed, key=score)


def rows(sheet) -> Iterator[tuple[int, list[Cell]]]:
    if isinstance(sheet, io.TextIOWrapper):
        sheet.seek(0)
        delimiter = csv_delimiter(sheet.read(32768))
        sheet.seek(0)
        consumed = 0
        maximum_record = MAX_COLUMNS * (2 * MAX_TEXT + 3)

        def bounded_lines():
            nonlocal consumed
            while line := sheet.readline(maximum_record + 1):
                consumed += len(line)
                if consumed > maximum_record:
                    raise SpreadsheetError("CSV record exceeds the maximum text size.")
                yield line

        reader = csv.reader(bounded_lines(), delimiter=delimiter, strict=True)

        def decoded():
            nonlocal consumed
            while True:
                number = reader.line_num + 1
                consumed = 0
                try:
                    values = next(reader)
                except StopIteration:
                    return
                if any(len(value) > MAX_TEXT or "\x00" in value for value in values):
                    raise SpreadsheetError(
                        f"CSV rows must contain text of at most {MAX_TEXT} characters per cell."
                    )
                yield number, [Cell(value) for value in values]

        source = decoded()
    else:
        sheet.reset_dimensions()

        def decoded_excel():
            for number, values in enumerate(sheet.iter_rows(), 1):
                yield (
                    number,
                    [
                        Cell(
                            cell.value,
                            getattr(cell, "number_format", None),
                            cell.data_type in {"f", "e"},
                            cell.data_type == "f",
                        )
                        for cell in values
                    ],
                )

        source = decoded_excel()
    cells = 0
    for number, values in source:
        cells += len(values)
        if (
            number > MAX_ROWS + MAX_HEADER
            or len(values) > MAX_COLUMNS
            or cells > MAX_CELLS
        ):
            raise SpreadsheetError("Spreadsheet exceeds the row, column or cell limit.")
        yield number, values


def safe_csv(value):
    if not isinstance(value, str):
        return value
    if value.startswith(("'", "\t", "\r", "\n")) or value.lstrip().startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value


def download_file(file_format, headers, records, title):
    file = TemporaryFile()
    try:
        if file_format == "csv":
            stream = io.TextIOWrapper(
                file, encoding="utf-8-sig", newline="", write_through=True
            )
            try:
                writer = csv.writer(stream)
                writer.writerow(headers)
                writer.writerows([safe_csv(value) for value in row] for row in records)
            finally:
                stream.detach()
        else:
            workbook = Workbook(write_only=True)
            sheet = workbook.create_sheet(title)
            sheet.freeze_panes = "A2"
            for index, header in enumerate(headers, 1):
                column = sheet.column_dimensions[get_column_letter(index)]
                column.width = min(42, max(18, len(header) + 4))
                if re.match(r"(Serial|IMEI|Barcode|Service tag|Asset code)", header):
                    column.number_format = "@"
            heading = []
            for header in headers:
                cell = WriteOnlyCell(sheet, header)
                cell.fill = PatternFill("solid", fgColor="EAECE5")
                cell.font = Font(bold=True, color="30352F")
                heading.append(cell)
            sheet.append(heading)
            count = 1
            for row in records:
                values = []
                for value in row:
                    cell = WriteOnlyCell(sheet, value)
                    if isinstance(value, str):
                        cell.data_type = "s"
                        cell.number_format = "@"
                    elif isinstance(value, date):
                        cell.number_format = "yyyy-mm-dd"
                    elif isinstance(value, Decimal):
                        cell.number_format = "#,##0.00"
                    values.append(cell)
                sheet.append(values)
                count += 1
            sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{count}"
            workbook.save(file)
        file.seek(0)
        return file
    except BaseException:
        file.close()
        raise
