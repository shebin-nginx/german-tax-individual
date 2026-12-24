"""Made-up papers for the tests, written without extra libraries."""
import zipfile

HEIC = "AAAAJGZ0eXBoZWljAAAAAG1pZjFNaVBybWlhZk1pSEJoZWljAAABhW1ldGEAAAAAAAAAIWhkbHIAAAAAAAAAAHBpY3QAAAAAAAAAAAAAAAAAAAAAJGRpbmYAAAAcZHJlZgAAAAAAAAABAAAADHVybCAAAAABAAAADnBpdG0AAAAAAAEAAAAjaWluZgAAAAAAAQAAABVpbmZlAgAAAAABAABodmMxAAAAAOVpcHJwAAAAxGlwY28AAAATY29scm5jbHgAAgACAAaAAAAADGNsbGkAywBAAAAAFGlzcGUAAAAAAAAAQAAAAEAAAAAJaXJvdAAAAAAQcGl4aQAAAAADCAgIAAAAcGh2Y0MBA3AAAACwAAAAAAAe8AD8/fj4AAALA6AAAQAXQAEMAf//A3AAAAMAsAAAAwAAAwAecCShAAEAIkIBAQNwAAADALAAAAMAAAMAHqAUIEHBj4h7kWVTcCAgYAiiAAEACUQBwGFyyERTZAAAABlpcG1hAAAAAAAAAAEAAQaBAgMFhoQAAAAeaWxvYwAAAABEAAABAAEAAAABAAABuQAAACwAAAABbWRhdAAAAAAAAAA8AAAAKCgBr6LqRoF8xf6hDf+5//07j7Da//7k/P4QW+tU/p/9Pm4HCZqbVH4="


def pdf(*lines):
    return pages(lines)


def pages(*sheets, turn=0, extra=b"", form=b"", more=(), also=b""):
    """A PDF with one page for each list of lines. None is a scanned page: a picture without any text. turn: the sheet lies on its side and is turned for the reader. also: more drawing on every page."""
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[%s]/Count %d>>" % (b" ".join(b"%d 0 R" % (5 + 2 * n) for n in range(len(sheets))), len(sheets)),
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>", b"<</Type/XObject/Subtype/Image/Width 1/Height 1/ColorSpace/DeviceGray/BitsPerComponent 8/Length 1>>stream\n\x80\nendstream"]
    at = {0: b"1 0 0 1 60 760", 90: b"0 1 -1 0 60 60", 180: b"-1 0 0 -1 535 60", 270: b"0 -1 1 0 535 760"}[turn]
    for n, lines in enumerate(sheets):
        body = b"q 500 0 0 700 40 70 cm /P Do Q" if lines is None else b"BT /F1 12 Tf " + at + b" Tm 16 TL " + b" ".join(b"(" + x.encode("latin1").replace(b"(", b"\\(").replace(b")", b"\\)") + b") Tj T*" for x in lines) + b" ET"
        body += b" " + also
        objs += [b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]" + (b"/Rotate %d" % turn if turn else b"") + extra + b"/Contents %d 0 R/Resources<</Font<</F1 3 0 R>>/XObject<</P 4 0 R>>>>>>" % (6 + 2 * n), b"<</Length %d>>stream\n%s\nendstream" % (len(body), body)]
    objs[0] = b"<</Type/Catalog/Pages 2 0 R" + form + b">>"
    objs += more
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (n, o)
    x, k = len(out), len(objs) + 1
    return out + b"xref\n0 %d\n0000000000 65535 f \n" % k + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (k, x)


def form(value):
    """A form with one box that a person filled in, and a remark put on top of the page."""
    look = b"BT /F1 10 Tf 2 4 Td (Bezahlt am 05.11.2025) Tj ET"
    return pages(["Antrag auf Erstattung", "Betrag in EUR:"], extra=b"/Annots[7 0 R 8 0 R]", form=b"/AcroForm<</Fields[7 0 R]/DR<</Font<</F1 3 0 R>>>>/DA(/F1 10 Tf 0 g)>>", more=[
        b"<</Type/Annot/Subtype/Widget/FT/Tx/T(betrag)/V(%s)/Rect[160 738 300 756]/F 4/DA(/F1 10 Tf 0 g)/P 5 0 R>>" % value.encode("latin1"),
        b"<</Type/Annot/Subtype/FreeText/Rect[60 600 260 620]/F 4/Contents(Bezahlt)/DA(/F1 10 Tf 0 g)/AP<</N 9 0 R>>/P 5 0 R>>",
        b"<</Type/XObject/Subtype/Form/BBox[0 0 200 20]/Resources<</Font<</F1 3 0 R>>>>/Length %d>>stream\n%s\nendstream" % (len(look), look)])


def sheet(path, rows, dates=()):
    """A spreadsheet. dates: the columns that Excel shows as a date."""
    x = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    cell = lambda n, v: f'<c t="inlineStr"><is><t>{v}</t></is></c>' if isinstance(v, str) else f'<c s="{1 if n in dates else 2}"><v>{v}</v></c>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{x}"><workbookPr/></workbook>')
        z.writestr("xl/styles.xml", f'<styleSheet xmlns="{x}"><numFmts><numFmt numFmtId="164" formatCode="dd\\.mm\\.yyyy"/><numFmt numFmtId="165" formatCode="#,##0.00\\ &quot;day&quot;"/></numFmts>'
                                    '<cellXfs><xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="165"/></cellXfs></styleSheet>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{x}"><sheetData>' + "".join("<row>" + "".join(cell(n, v) for n, v in enumerate(r)) + "</row>" for r in rows) + "</sheetData></worksheet>")


def docx(path, text):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>')
