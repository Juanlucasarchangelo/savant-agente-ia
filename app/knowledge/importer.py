"""Local, bounded extraction of administrator-supplied technical references."""
from io import BytesIO
from hashlib import sha256
from pathlib import PurePosixPath
import re
from uuid import NAMESPACE_URL, uuid5

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 100
MAX_CHARS = 200_000
MAX_PARTS = 250
PART_SIZE = 6000


def clean(text):
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    text = ''.join(c for c in text if c in '\n\t' or (c.isprintable() and c != '\x00'))
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def split(text):
    while text:
        end = min(len(text), PART_SIZE)
        if end < len(text):
            boundary = max(text.rfind('\n', end // 2, end), text.rfind(' ', end // 2, end))
            if boundary > 0:
                end = boundary
        part, text = text[:end].strip(), text[end:].lstrip()
        if part:
            yield part


def extract(raw, filename, title, category):
    """Return disabled article payloads; never save or execute the source file."""
    filename = clean(PurePosixPath(filename.replace('\\', '/')).name)
    title, category = clean(title), clean(category)
    if not filename or not title or not category or '\n' in filename or '\t' in filename:
        raise ValueError('Preencha os dados do documento.')
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError('Arquivo vazio ou superior a 10 MB.')
    suffix = PurePosixPath(filename).suffix.lower()
    if suffix == '.pdf':
        if not raw.startswith(b'%PDF-'):
            raise ValueError('O arquivo não é um PDF válido.')
        from pypdf import PdfReader
        try:
            reader = PdfReader(BytesIO(raw))
            if reader.is_encrypted:
                raise ValueError('PDF protegido por senha. Envie uma cópia sem proteção.')
            if len(reader.pages) > MAX_PAGES:
                raise ValueError('PDF com mais de 100 páginas. Divida o documento.')
            pages = ((i, p.extract_text() or '') for i, p in enumerate(reader.pages, 1))
            return build(pages, raw, filename, title, category, True)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError('Não foi possível ler o PDF. Verifique se o arquivo está íntegro.') from exc
    if suffix == '.txt':
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('Salve o arquivo TXT em UTF-8 antes de importar.') from exc
        return build([(1, text)], raw, filename, title, category, False)
    raise ValueError('Formato não suportado. Utilize PDF ou TXT.')


def build(pages, raw, filename, title, category, pdf):
    digest = sha256(raw).hexdigest()
    drafts, skipped, total = [], [], 0
    for page, text in pages:
        text = clean(text)
        if not text:
            skipped.append(page)
            continue
        total += len(text)
        if total > MAX_CHARS:
            raise ValueError('Documento com mais de 200.000 caracteres. Divida o arquivo.')
        parts = list(split(text))
        for number, part in enumerate(parts, 1):
            label = (f' — p. {page}' if pdf else '') + (f' · trecho {number}' if len(parts) > 1 else '')
            source = filename + (f' — página {page}' if pdf else '')
            identity = '\0'.join((digest, filename, title, category, str(page), str(number)))
            drafts.append(dict(id=str(uuid5(NAMESPACE_URL, 'imbr-knowledge:' + identity)),
                               title=title[:160-len(label)]+label, category=category,
                               source=source, content=part, enabled=False))
            if len(drafts) > MAX_PARTS:
                raise ValueError('Documento com muitos trechos. Divida o arquivo.')
    if not drafts:
        raise ValueError('Nenhum texto extraível. PDFs digitalizados precisam de OCR antes da importação.')
    return drafts, skipped
