"""Extract bounded text from an untrusted submission inside a networkless process."""
import pathlib
import re
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = pathlib.Path('/job')
SOURCE = ROOT / 'input'
LIMIT = 200 * 1024 * 1024
CONTEXT = 80_000
OUTPUTS = ('summary', 'project-structure', 'functions', 'classes',
           'dependencies', 'architecture', 'algorithms', 'documentation')
LANGUAGES = {'.java', '.py', '.c', '.h', '.cpp', '.hpp', '.cc', '.js', '.jsx', '.ts', '.tsx', '.m', '.sql'}
MANIFESTS = {'pom.xml', 'build.gradle', 'build.gradle.kts', 'requirements.txt',
             'pyproject.toml', 'package.json', 'makefile', 'cmakelists.txt'}
SKIP = {'.git', 'node_modules', 'vendor', 'build', 'dist', 'target', '.venv', '__pycache__'}
SECRET = re.compile(r'(?i)(-----BEGIN [^-]*PRIVATE KEY|\b(?:api.?key|password|secret|token|credential)\s*["\x27]?\s*[:=]|\b(?:gh[pousr]_|gsk_|AKIA)[a-z0-9_]{12,})')


def clean(value):
    return '\n'.join('[redacted]' if SECRET.search(line) else line for line in value.splitlines())


def entries(archive):
    items = archive.infolist()
    if len(items) > 5000 or sum(item.file_size for item in items) > LIMIT:
        raise ValueError('Archive exceeds expanded size or entry limits.')
    seen = set()
    for item in items:
        name = item.filename
        parts = name.rstrip('/').split('/')
        if (any(part in ('', '.', '..') or ':' in part for part in parts)
                or '\\' in name or any(ord(char) < 32 for char in name)
                or name in seen or len(name) > 512
                or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)):
            raise ValueError('Archive contains an unsafe path or file.')
        seen.add(name)
    return [item for item in items if not item.is_dir()]


def folder_context():
    result = {name: [] for name in OUTPUTS}
    languages = set()
    with zipfile.ZipFile(SOURCE) as archive:
        for item in sorted(entries(archive), key=lambda value: value.filename):
            path = pathlib.PurePosixPath(item.filename)
            name = path.name.lower()
            if (any(part.lower() in SKIP for part in path.parts)
                    or name.startswith('.') or re.search(r'(?i)secret|credential|keystore|private.?key', name)):
                continue
            if path.suffix.lower() in {'.zip', '.tar', '.gz', '.7z', '.rar'}:
                continue
            if path.suffix.lower() in LANGUAGES:
                languages.add(path.suffix.lower())
            is_source = path.suffix.lower() in LANGUAGES
            is_manifest = name in MANIFESTS
            is_doc = name.startswith(('readme', 'architecture', 'design')) or path.suffix.lower() == '.md'
            if not (is_source or is_manifest or is_doc):
                continue
            result['project-structure'].append(clean(str(path)))
            if item.file_size > 1024 * 1024:
                continue
            data = archive.read(item)
            if b'\x00' in data:
                continue
            try:
                body = clean(data.decode('utf-8'))
            except UnicodeError:
                continue
            if '[redacted]' in body and name not in MANIFESTS and not (is_doc or is_source):
                continue
            if is_doc:
                result['documentation'].append(f'{path}\n{body[:6000]}')
                if re.search(r'(?i)architect|data flow|design', body):
                    result['architecture'].append(f'{path}\n{body[:3500]}')
            if is_manifest:
                result['dependencies'].append(f'{path}\n{body[:4500]}')
            if is_source:
                scan_source(path, body, result)
    result['summary'] = [f'Source extensions: {", ".join(sorted(languages)) or "none"}.',
                         f'Included paths: {len(result["project-structure"])}.',
                         'Extracted from source and documentation without executing the project.']
    if not any(result[name] for name in ('documentation', 'functions', 'dependencies', 'classes', 'architecture', 'algorithms')):
        raise ValueError('Archive contains no readable supported source or documentation.')
    for name, lines in result.items():
        content = '\n\n'.join(lines).strip() or 'Insufficient source evidence.'
        (ROOT / (name + '.txt')).write_text(content[:CONTEXT], encoding='utf-8')


DECLARATIONS = {
    '.py': r'(?:async )?def\s+\w+\s*\(',
    '.js': r'(?:async\s+)?(?:function\s+\w+|\w+\s*=\s*(?:async\s*)?)\s*\(',
    '.jsx': r'(?:async\s+)?function\s+\w+\s*\(',
    '.ts': r'(?:async\s+)?(?:function\s+)?\w+\s*\([^;]*\)\s*(?::[^={]+)?\s*\{',
    '.tsx': r'(?:async\s+)?function\s+\w+\s*\(',
    '.m': r'function\s+',
}
TYPED = r'(?:[\w<>\[\]*&]+\s+)+\w+\s*\([^;]*\)\s*(?:throws\s+[^\{]+)?\s*\{'


def scan_source(path, body, result):
    declaration = DECLARATIONS.get(path.suffix.lower(), TYPED)
    functions = []
    classes = []
    signals = []
    for raw in body.splitlines():
        line = raw.strip()[:240]
        if re.match(declaration, line):
            functions.append(line)
        if re.search(r'\b(class|interface|struct|enum)\s+\w+', line):
            classes.append(line)
        if re.search(r'\b(for|while|sort|search|recursive|queue|stack)\b', line, re.I):
            signals.append(line)
    for key, lines in [('functions', functions), ('classes', classes), ('algorithms', signals)]:
        if lines:
            result[key].append(str(path) + '\n' + '\n'.join(lines[:30]))
    if re.search(r'(?i)(controller|service|repository|router|store)', path.stem):
        result['architecture'].append(f'{path} (component name and declarations)\n' + '\n'.join((classes + functions)[:15]))


def run(*command):
    return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=True, timeout=20).stdout.decode('utf-8', errors='replace')


def ocr(path):
    try:
        return run('tesseract', path, 'stdout')
    except FileNotFoundError:
        # Fedora can ship the OCR library and model without the command-line tool.
        import ctypes as c
        try:
            tess = c.CDLL('libtesseract.so.5.5')
            lept = c.CDLL('libleptonica.so.6')
        except OSError as error:
            raise FileNotFoundError('Tesseract executable or library') from error
        ptr = c.c_void_p
        tess.TessBaseAPICreate.restype = ptr
        tess.TessBaseAPIInit3.argtypes = (ptr, c.c_char_p, c.c_char_p)
        tess.TessBaseAPISetImage2.argtypes = (ptr, ptr)
        tess.TessBaseAPIGetUTF8Text.argtypes = (ptr,)
        tess.TessBaseAPIGetUTF8Text.restype = ptr
        tess.TessDeleteText.argtypes = (ptr,)
        tess.TessBaseAPIDelete.argtypes = (ptr,)
        lept.pixRead.argtypes = (c.c_char_p,)
        lept.pixRead.restype = ptr
        lept.pixDestroy.argtypes = (c.POINTER(ptr),)
        model = b'/usr/share/tesseract/tessdata'
        engine = tess.TessBaseAPICreate()
        image = ptr(lept.pixRead(path.encode()))
        text = None
        try:
            if not engine or not image or tess.TessBaseAPIInit3(engine, model, b'eng'):
                raise ValueError('The local English OCR model could not load.')
            tess.TessBaseAPISetImage2(engine, image)
            text = tess.TessBaseAPIGetUTF8Text(engine)
            return c.string_at(text).decode('utf-8', errors='replace') if text else ''
        finally:
            if text:
                tess.TessDeleteText(text)
            if engine:
                tess.TessBaseAPIDelete(engine)
            if image:
                lept.pixDestroy(c.byref(image))


def pdf():
    info = run('pdfinfo', str(SOURCE))
    pages = int(re.search(r'^Pages:\s+(\d+)', info, re.M).group(1))
    if pages > 100:
        raise ValueError('PDF exceeds 100 pages.')
    text = run('pdftotext', '-f', '1', '-l', str(pages), str(SOURCE), '-').split('\f')
    for page in range(1, pages + 1):
        content = text[page - 1].strip() if page <= len(text) else ''
        if len(content) < 20:
            run('pdftoppm', '-f', str(page), '-l', str(page), '-scale-to', '1600',
                '-singlefile', '-png', str(SOURCE), '/tmp/ocr')
            content += '\n' + ocr('/tmp/ocr.png')
        yield f'Page {page}', content.strip()


def slides():
    with zipfile.ZipFile(SOURCE) as archive:
        items = [item for item in entries(archive) if re.fullmatch(r'ppt/slides/slide\d+.xml', item.filename)]
        items.sort(key=lambda item: int(re.search(r'(\d+)\.xml', item.filename).group(1)))
        if not items or len(items) > 100:
            raise ValueError('Slides must contain 1–100 PPTX slides.')
        for number, item in enumerate(items, 1):
            if item.file_size > 1024 * 1024:
                raise ValueError('Slide XML exceeds the extraction limit.')
            xml = archive.read(item)
            if b'<!DOCTYPE' in xml or b'<!ENTITY' in xml:
                raise ValueError('Unsafe slide XML.')
            root = ET.fromstring(xml)
            content = '\n'.join(element.text for element in root.iter()
                                if element.tag.endswith('}t') and element.text)
            yield f'Slide {number}', content.strip()


def main():
    if sys.argv[1] == 'zip':
        folder_context()
        return
    pages = list(pdf() if sys.argv[1] == 'pdf' else slides())
    if not any(content for _, content in pages):
        raise ValueError('No readable text was found. For image-only slides, upload a PDF for OCR.')
    output = '\n\n'.join(f'{label}\n{clean(content)[:6000] or "[No readable text]"}'
                         for label, content in pages)
    (ROOT / 'syllabus.txt').write_text(output[:CONTEXT], encoding='utf-8')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, zipfile.BadZipFile, ET.ParseError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError:
        print('Install the local PDF/OCR tools listed in the README.', file=sys.stderr)
        sys.exit(1)
    except (subprocess.SubprocessError, AttributeError):
        print('The document could not be extracted within the processing limits.', file=sys.stderr)
        sys.exit(1)
