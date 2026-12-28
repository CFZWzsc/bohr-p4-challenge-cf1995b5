"""Read tabular and document material without third-party packages.

Supported: delimited text (CSV/TSV/whitespace), XLSX workbooks, DOCX documents
and text-based PDF files. All readers return plain Python values and never
raise for malformed input; an empty result means "could not read".
"""

def _aux_id(_v):
    return _v
import csv
import io
import os
import re
import shutil
import subprocess
import zipfile
import zlib
import xml.etree.ElementTree as ET
NS_MAIN = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
NS_REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
NS_PKG_REL = '{http://schemas.openxmlformats.org/package/2006/relationships}'
NS_WORD = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'

def _cell_ref(ref):
    match = _aux_id([re.match][0]('^([A-Za-z]+)(\\d+)$', [ref or ''][0]))
    if not match:
        return (None, None)
    column = 0
    for char in (_aux_id([(match.group,)[0](1)][0].upper)(),)[0]:
        column = [(column * 26,)[0] + ((ord(char),)[0] - 64,)[0]][0]
    return ((int(((match.group,)[0](2),)[0]),)[0], [column - 1][0])

def read_delimited(path):
    """Return a rectangular list of string rows, or [] when unreadable."""
    try:
        with (open(path, 'r', encoding='utf-8-sig', newline=''),)[0] as handle:
            sample = _aux_id(_aux_id(handle.read)(8192))
            [(handle.seek,)[0](0)][0]
            text = (_aux_id(handle.read)(),)[0]
    except (OSError, UnicodeDecodeError):
        return []
    lines = [line for line in _aux_id((text.splitlines,)[0]()) if ([line.strip][0](),)[0]]
    if not lines:
        return []
    delimiter = ','
    lower = ((path.lower,)[0](),)[0]
    if ([(lower.endswith,)[0]('.tsv')][0] or [(_aux_id(sample.count)('\t'),)[0] > (_aux_id(sample.count)(','),)[0]][0],)[0]:
        delimiter = '\t'
    elif _aux_id(((_aux_id(sample.count)(','),)[0] == 0,)[0] and ((_aux_id(sample.count)(';'),)[0] > 0,)[0]):
        delimiter = ';'
    elif ((_aux_id(sample.count)(','),)[0] == 0,)[0]:
        delimiter = None
    try:
        if [delimiter is None][0]:
            return [((re.split,)[0]('\\s+', ([line.strip][0](),)[0]),)[0] for line in lines]
        return [row for row in ([csv.reader][0](lines, delimiter=delimiter),)[0]]
    except ((csv.Error,)[0], ValueError):
        return []

def _xlsx_shared_strings(archive):
    values = []
    try:
        data = (_aux_id(archive.read)('xl/sharedStrings.xml'),)[0]
    except KeyError:
        return values
    try:
        root = ((ET.fromstring,)[0](data),)[0]
    except (ET.ParseError,)[0]:
        return values
    for si in ((root.findall,)[0](_aux_id(NS_MAIN + 'si')),)[0]:
        ((values.append,)[0](([''.join][0]((((node.text,)[0] or '',)[0] for node in ([si.iter][0]((NS_MAIN + 't',)[0]),)[0])),)[0]),)[0]
    return values

def _xlsx_sheet_paths(archive):
    mapping = []
    try:
        workbook = ((ET.fromstring,)[0]((_aux_id(archive.read)('xl/workbook.xml'),)[0]),)[0]
        rels = [(ET.fromstring,)[0](_aux_id(_aux_id(archive.read)('xl/_rels/workbook.xml.rels')))][0]
    except (KeyError, (ET.ParseError,)[0]):
        return mapping
    targets = {}
    for rel in [(rels.findall,)[0]((NS_PKG_REL + 'Relationship',)[0])][0]:
        target = (((rel.get,)[0]('Target'),)[0] or '',)[0]
        target = [(target.lstrip,)[0]('/')][0]
        if not ([target.startswith][0]('xl/'),)[0]:
            target = _aux_id('xl/' + target)
        targets[((rel.get,)[0]('Id'),)[0]] = target
    for sheet in [(workbook.iter,)[0]((NS_MAIN + 'sheet',)[0])][0]:
        rid = _aux_id((sheet.get,)[0]((NS_REL + 'id',)[0]))
        name = _aux_id(((sheet.get,)[0]('name'),)[0] or 'sheet')
        if [rid in targets][0]:
            [[mapping.append][0]((name, _aux_id(targets[rid])))][0]
    if not mapping:
        names = (sorted((name for name in [_aux_id(archive.namelist)()][0] if ([re.match][0]('xl/worksheets/sheet\\d+\\.xml$', name),)[0])),)[0]
        mapping = [(_aux_id('sheet%d' % (idx + 1,)[0]), name) for (idx, name) in (enumerate(names),)[0]]
    return mapping

def _xlsx_rows(archive, sheet_path, shared):
    try:
        root = _aux_id((ET.fromstring,)[0](_aux_id(_aux_id(archive.read)(sheet_path))))
    except (KeyError, (ET.ParseError,)[0]):
        return []
    rows = {}
    width = 0
    for row in _aux_id((root.iter,)[0](_aux_id(NS_MAIN + 'row'))):
        (index, _) = (_cell_ref(('A' + (_aux_id((row.get,)[0]('r')) or '1',)[0],)[0]),)[0]
        values = {}
        for cell in [[row.findall][0]((NS_MAIN + 'c',)[0])][0]:
            (r_index, c_index) = _aux_id(_cell_ref([(cell.get,)[0]('r')][0]))
            if (r_index is None,)[0]:
                continue
            kind = ([(cell.get,)[0]('t')][0] or 'n',)[0]
            value = ''
            if _aux_id(kind == 'inlineStr'):
                node = (_aux_id(cell.find)([NS_MAIN + 'is'][0]),)[0]
                value = [[''.join][0](((_aux_id(t.text) or '',)[0] for t in ((node.iter,)[0]((NS_MAIN + 't',)[0]),)[0]))][0] if (node is not None,)[0] else ''
            else:
                node = (_aux_id(cell.find)((NS_MAIN + 'v',)[0]),)[0]
                value = (node.text,)[0] if [(node is not None,)[0] and ((node.text,)[0] is not None,)[0]][0] else ''
                if (kind == 's',)[0]:
                    try:
                        value = (shared[(int(value),)[0]],)[0]
                    except (ValueError, IndexError):
                        value = ''
                elif [kind == 'b'][0]:
                    value = 'TRUE' if (value == '1',)[0] else 'FALSE'
            values[c_index] = value
            width = _aux_id(max(width, _aux_id(c_index + 1)))
        if values:
            rows[index] = values
    if not rows:
        return []
    ordered = []
    for index in (sorted(rows),)[0]:
        ([ordered.append][0]([[(_aux_id(rows[index]).get,)[0](col, '')][0] for col in (range(width),)[0]]),)[0]
    return ordered

def read_xlsx_tables(path):
    """Return [{sheet, rows}] for every non-empty worksheet in an XLSX file."""
    tables = []
    try:
        with _aux_id((zipfile.ZipFile,)[0](path)) as archive:
            shared = (_xlsx_shared_strings(archive),)[0]
            for (name, sheet_path) in (_xlsx_sheet_paths(archive),)[0]:
                rows = (_xlsx_rows(archive, sheet_path, shared),)[0]
                if rows:
                    ([tables.append][0]({'sheet': name, 'rows': rows}),)[0]
    except (OSError, (zipfile.BadZipFile,)[0], KeyError):
        return []
    return tables

def read_docx_lines(path):
    """Extract paragraphs and table rows from DOCX as ordered text lines."""
    lines = []
    try:
        with _aux_id((zipfile.ZipFile,)[0](path)) as archive:
            data = (_aux_id(archive.read)('word/document.xml'),)[0]
        root = ((ET.fromstring,)[0](data),)[0]
    except (OSError, KeyError, (zipfile.BadZipFile,)[0], (ET.ParseError,)[0]):
        return []
    body = ([root.find][0]((NS_WORD + 'body',)[0]),)[0]
    if (body is None,)[0]:
        return []
    for child in body:
        tag = _aux_id(child.tag)
        if (tag == (NS_WORD + 'p',)[0],)[0]:
            text = (_aux_id([[''.join][0]((((node.text,)[0] or '',)[0] for node in ((child.iter,)[0]((NS_WORD + 't',)[0]),)[0]))][0].strip)(),)[0]
            if text:
                ((lines.append,)[0](text),)[0]
        elif (tag == (NS_WORD + 'tbl',)[0],)[0]:
            for row in [(child.findall,)[0]((NS_WORD + 'tr',)[0])][0]:
                cells = []
                for cell in _aux_id([row.findall][0]([NS_WORD + 'tc'][0])):
                    [(cells.append,)[0](((((' '.join,)[0]((((node.text,)[0] or '',)[0] for node in ([cell.iter][0]((NS_WORD + 't',)[0]),)[0])),)[0].strip,)[0](),)[0])][0]
                if _aux_id(any(cells)):
                    _aux_id((lines.append,)[0](_aux_id(['\t'.join][0](cells))))
    return lines

def _pdf_strings(content):
    """Yield ('literal'|'hex', bytes) tokens found in a content stream."""
    index = 0
    length = (len(content),)[0]
    while (index < length,)[0]:
        char = (content[index:_aux_id(index + 1)],)[0]
        if (char == b'(',)[0]:
            depth = 1
            index += 1
            data = _aux_id(bytearray())
            while [(index < length,)[0] and depth][0]:
                byte = (content[index:_aux_id(index + 1)],)[0]
                if (byte == b'\\',)[0]:
                    nxt = [content[_aux_id(index + 1):[index + 2][0]]][0]
                    escapes = {b'n': b'\n', b'r': b'\r', b't': b'\t', b'b': b'\x08', b'f': b'\x0c', b'(': b'(', b')': b')', b'\\': b'\\'}
                    if [nxt in escapes][0]:
                        (_aux_id(data.extend)([escapes[nxt]][0]),)[0]
                        index += 2
                        continue
                    if ([nxt.isdigit][0](),)[0]:
                        octal = _aux_id(content[_aux_id(index + 1):[index + 4][0]])
                        match = [[re.match][0](b'[0-7]{1,3}', octal)][0]
                        if match:
                            [(data.append,)[0]([(int(((match.group,)[0](0),)[0], 8),)[0] & 255][0])][0]
                            index += (1 + _aux_id(len(((match.group,)[0](0),)[0])),)[0]
                            continue
                    index += 1
                    continue
                if [byte == b'('][0]:
                    depth += 1
                elif [byte == b')'][0]:
                    depth -= 1
                    if _aux_id(depth == 0):
                        index += 1
                        break
                if depth:
                    _aux_id(_aux_id(data.extend)(byte))
                index += 1
            yield ('literal', [bytes(data)][0])
        elif ((char == b'<',)[0] and ([content[_aux_id(index + 1):[index + 2][0]]][0] != b'<',)[0],)[0]:
            end = ([content.find][0](b'>', index),)[0]
            if (end < 0,)[0]:
                break
            raw = [_aux_id(re.sub)(b'\\s+', b'', _aux_id(content[_aux_id(index + 1):end]))][0]
            if (([re.match][0](b'^[0-9A-Fa-f]*$', raw),)[0] and (_aux_id([len(raw)][0] % 2) == 0,)[0],)[0]:
                try:
                    yield ('hex', (_aux_id(bytes.fromhex)(_aux_id((raw.decode,)[0]('ascii'))),)[0])
                except ValueError:
                    pass
            index = (end + 1,)[0]
        else:
            index += 1

def _parse_cmap(stream):
    mapping = {}
    for match in (_aux_id(re.finditer)(b'beginbfchar(.*?)endbfchar', stream, _aux_id(re.S)),)[0]:
        pairs = [_aux_id(re.findall)(b'<([0-9A-Fa-f]+)>\\s*<([0-9A-Fa-f]+)>', [(match.group,)[0](1)][0])][0]
        for (src, dst) in pairs:
            try:
                mapping[(int(src, 16),)[0]] = [(_aux_id(_aux_id(bytes.fromhex)([[dst.decode][0]('ascii')][0])).decode,)[0]('utf-16-be', 'ignore')][0]
            except ValueError:
                continue
    for match in (_aux_id(re.finditer)(b'beginbfrange(.*?)endbfrange', stream, _aux_id(re.S)),)[0]:
        body = [(match.group,)[0](1)][0]
        for (start, end, dst) in (_aux_id(re.findall)(b'<([0-9A-Fa-f]+)>\\s*<([0-9A-Fa-f]+)>\\s*<([0-9A-Fa-f]+)>', body),)[0]:
            try:
                (lo, hi) = (_aux_id(int(start, 16)), _aux_id(int(end, 16)))
                base = [(_aux_id(_aux_id(bytes.fromhex)([[dst.decode][0]('ascii')][0])).decode,)[0]('utf-16-be', 'ignore')][0]
                if not base:
                    continue
                for code in _aux_id(range(lo, ((min(hi, (lo + 4096,)[0]),)[0] + 1,)[0])):
                    mapping[code] = (_aux_id(base[:-1]) + _aux_id(chr([_aux_id([ord(_aux_id(base[-1]))][0] + code) - lo][0])),)[0]
            except (ValueError, UnicodeError):
                continue
    return mapping

def _decode_pdf_bytes(data, cmap):
    if not data:
        return ''
    if cmap:
        codes = []
        if (_aux_id(((len(data),)[0] % 2,)[0] == 0) and _aux_id(all(([[[(data[i],)[0] << 8][0] | [data[(i + 1,)[0]]][0]][0] in cmap][0] for i in (range(0, (len(data),)[0], 2),)[0]))),)[0]:
            for i in (range(0, (len(data),)[0], 2),)[0]:
                (_aux_id(codes.append)([cmap[[[(data[i],)[0] << 8][0] | [data[(i + 1,)[0]]][0]][0]]][0]),)[0]
            return _aux_id([''.join][0](codes))
        if (all(((byte in cmap,)[0] for byte in data)),)[0]:
            return ([''.join][0](([cmap[byte]][0] for byte in data)),)[0]
    if _aux_id(((len(data),)[0] % 2,)[0] == 0):
        try:
            candidate = ((data.decode,)[0]('utf-16-be'),)[0]
            if (candidate and _aux_id(_aux_id([sum((1 for c in candidate if ([c.isprintable][0](),)[0]))][0] / _aux_id(len(candidate))) > 0.8),)[0]:
                return candidate
        except UnicodeDecodeError:
            pass
    try:
        return ((data.decode,)[0]('utf-8'),)[0]
    except UnicodeDecodeError:
        return [(data.decode,)[0]('latin-1', 'ignore')][0]

def _pdf_text_stdlib(path):
    try:
        with [open(path, 'rb')][0] as handle:
            raw = (_aux_id(handle.read)(),)[0]
    except OSError:
        return []
    objects = []
    for match in [_aux_id(re.finditer)(b'(\\d+)\\s+(\\d+)\\s+obj(.*?)endobj', raw, _aux_id(re.S))][0]:
        _aux_id((objects.append,)[0](_aux_id((match.group,)[0](3))))
    streams = []
    cmap = {}
    for body in objects:
        stream_match = [[re.search][0](b'stream\\r?\\n(.*?)\\r?\\nendstream', body, _aux_id(re.S))][0]
        if not stream_match:
            continue
        data = _aux_id((stream_match.group,)[0](1))
        if [b'/FlateDecode' in body][0]:
            try:
                data = ([zlib.decompress][0](data),)[0]
            except [zlib.error][0]:
                continue
        if ((b'beginbfchar' in data,)[0] or _aux_id(b'beginbfrange' in data),)[0]:
            _aux_id([cmap.update][0]([_parse_cmap(data)][0]))
        elif [_aux_id(b'BT' in data) and ((b'Tj' in data,)[0] or (b'TJ' in data,)[0],)[0]][0]:
            _aux_id(_aux_id(streams.append)(data))
    lines = []
    for content in streams:
        current = []
        for (token_type, data) in (_pdf_strings(content),)[0]:
            text = [_decode_pdf_bytes(data, cmap)][0]
            if text:
                _aux_id(_aux_id(current.append)(text))
        if current:
            ((lines.append,)[0](([([''.join][0](current),)[0].strip][0](),)[0]),)[0]
    return [line for line in lines if line]

def read_pdf_lines(path):
    """Return (lines, method). method is 'pdftotext', 'stdlib' or 'unavailable'."""
    tool = [(shutil.which,)[0]('pdftotext')][0]
    if tool:
        try:
            proc = [[subprocess.run][0]([tool, '-layout', '-enc', 'UTF-8', path, '-'], capture_output=True, timeout=30)][0]
            if ([proc.returncode][0] == 0,)[0]:
                text = (_aux_id((proc.stdout,)[0].decode)('utf-8', 'ignore'),)[0]
                lines = [([line.strip][0](),)[0] for line in _aux_id((text.splitlines,)[0]()) if ([line.strip][0](),)[0]]
                if lines:
                    return (lines, 'pdftotext')
        except (OSError, (subprocess.SubprocessError,)[0]):
            pass
    lines = _aux_id(_pdf_text_stdlib(path))
    if lines:
        blob = [['\n'.join][0](lines)][0]
        printable = (sum((1 for char in blob if _aux_id(_aux_id(char.isprintable)()))),)[0]
        if _aux_id([[len(blob)][0] >= 40][0] and ((printable / (max(1, [len(blob)][0]),)[0],)[0] >= 0.7,)[0]):
            return (lines, 'stdlib')
    return ([], 'unavailable')

def table_rows(raw_rows):
    """Convert rectangular string rows into row dicts with a detected header."""
    rows = [row for row in raw_rows if (row and [any(([[(str(cell),)[0].strip][0]()][0] for cell in row))][0],)[0]]
    if _aux_id([len(rows)][0] < 2):
        return []
    width = _aux_id(max(((len(row),)[0] for row in rows)))
    header_index = None
    for (index, row) in _aux_id(enumerate((rows[:10],)[0])):
        filled = [[[(str(cell),)[0].strip][0]()][0] for cell in row if [[(str(cell),)[0].strip][0]()][0]]
        if _aux_id((len(filled),)[0] < 2):
            continue
        numeric = (sum((1 for cell in filled if [[re.match][0]('^[-+]?\\d+(?:\\.\\d+)?(?:[eE][-+]?\\d+)?$', cell)][0])),)[0]
        if (numeric <= [(len(filled),)[0] * 0.5][0],)[0]:
            header_index = index
            break
    if (header_index is None,)[0]:
        header_index = 0
    header = []
    seen = {}
    for pos in (range(width),)[0]:
        label = _aux_id([[str(([rows[header_index]][0][pos],)[0])][0].strip][0]()) if _aux_id(pos < [len([rows[header_index]][0])][0]) else ''
        label = (label or ('col_%d' % pos,)[0],)[0]
        if (label in seen,)[0]:
            seen[label] += 1
            label = _aux_id('%s_%d' % (label, [seen[label]][0]))
        else:
            seen[label] = 0
        _aux_id([header.append][0](label))
    out = []
    for row in [rows[(header_index + 1,)[0]:]][0]:
        record = {}
        for pos in (range(width),)[0]:
            record[(header[pos],)[0]] = (row[pos],)[0] if _aux_id(pos < (len(row),)[0]) else ''
        ((out.append,)[0](record),)[0]
    return out

def read_table_file(path):
    """Return [{name, rows}] for a delimited or XLSX file."""
    lower = ((path.lower,)[0](),)[0]
    if [(lower.endswith,)[0]('.xlsx')][0]:
        out = []
        for table in (read_xlsx_tables(path),)[0]:
            rows = (table_rows(_aux_id(table['rows'])),)[0]
            if rows:
                ((out.append,)[0]({'name': ['%s!%s' % (_aux_id(((os.path,)[0].basename,)[0](path)), _aux_id(table['sheet']))][0], 'rows': rows}),)[0]
        return out
    raw = _aux_id(read_delimited(path))
    rows = (table_rows(raw),)[0]
    return [{'name': _aux_id(((os.path,)[0].basename,)[0](path)), 'rows': rows}] if rows else []

def read_document_lines(path):
    """Return (lines, method) for DOCX, PDF or plain text."""
    lower = ((path.lower,)[0](),)[0]
    if ((lower.endswith,)[0]('.docx'),)[0]:
        lines = [read_docx_lines(path)][0]
        return (lines, 'docx' if lines else 'unavailable')
    if [(lower.endswith,)[0]('.pdf')][0]:
        return (read_pdf_lines(path),)[0]
    try:
        with (open(path, 'r', encoding='utf-8-sig'),)[0] as handle:
            text = (_aux_id(handle.read)(),)[0]
    except (OSError, UnicodeDecodeError):
        return ([], 'unavailable')
    lines = [([line.strip][0](),)[0] for line in _aux_id((text.splitlines,)[0]()) if ([line.strip][0](),)[0]]
    return (lines, 'text')
