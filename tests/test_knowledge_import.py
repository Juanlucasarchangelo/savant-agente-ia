from io import BytesIO
import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
from test_admin_access import browser, PAYLOAD
from app.knowledge import importer
from app.knowledge.service import retrieve


def pdf_bytes(blank=False, encrypted=False):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({NameObject('/Type'):NameObject('/Font'), NameObject('/Subtype'):NameObject('/Type1'), NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 12 Tf 20 200 Td (Projetor cinema manual tecnico.) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(stream)
    if blank: writer.add_blank_page(width=300, height=300)
    if encrypted: writer.encrypt('test-password')
    result = BytesIO();writer.write(result);return result.getvalue()


def upload(client, raw, filename='manual.txt', **kwargs):
    return client.post('/admin/knowledge/import',params={'filename':filename,'title':'Manual de cinema','category':'Video'},content=raw,headers={'Content-Type':'application/octet-stream',**kwargs})


def test_import_requires_admin_and_same_origin(browser):
    client,_=browser
    assert upload(client,b'projetor cinema').status_code==401
    client.post('/admin/setup',json=PAYLOAD)
    assert upload(client,b'projetor cinema',Origin='https://evil.example').status_code==403


def test_txt_import_approval_and_dedup(browser):
    client,factory=browser;client.post('/admin/setup',json=PAYLOAD)
    raw='Projetor cinema: configuração técnica.'.encode()
    r=upload(client,raw);assert r.status_code==200,r.text
    assert r.json()=={'created':1,'duplicates':0,'pages_without_text':[]}
    row=client.get('/admin/knowledge').json()['articles'][0]
    assert row['enabled'] is False
    with factory() as db: assert not retrieve(db,'projetor cinema')
    detail=client.get('/admin/knowledge/'+row['id']).json()
    assert detail['content']==raw.decode()
    assert client.post('/admin/knowledge/'+row['id'],json={**detail,'enabled':True}).status_code==200
    assert upload(client,raw).json()['duplicates']==1
    assert len(client.get('/admin/knowledge').json()['articles'])==1
    with factory() as db: assert retrieve(db,'projetor cinema')[0]['trecho']==raw.decode()


def test_pdf_import_preserves_page_and_reports_blank(browser):
    client,_=browser;client.post('/admin/setup',json=PAYLOAD)
    r=upload(client,pdf_bytes(blank=True),'manual.pdf');assert r.status_code==200,r.text
    assert r.json()['pages_without_text']==[2]
    row=client.get('/admin/knowledge').json()['articles'][0]
    assert row['source']=='manual.pdf — página 1'
    assert 'Projetor cinema' in client.get('/admin/knowledge/'+row['id']).json()['content']


@pytest.mark.parametrize('filename,raw', [('bad.pdf',b'not pdf'),('bad.txt',b'\xff'),('bad.exe',b'text'),('blank.txt',b'   ')])
def test_invalid_import_no_partial_write(browser,filename,raw):
    client,_=browser;client.post('/admin/setup',json=PAYLOAD)
    assert upload(client,raw,filename).status_code==422
    assert client.get('/admin/knowledge').json()['articles']==[]


def test_encrypted_and_size_limits(browser,monkeypatch):
    client,_=browser;client.post('/admin/setup',json=PAYLOAD)
    assert upload(client,pdf_bytes(encrypted=True),'locked.pdf').status_code==422
    monkeypatch.setattr('app.api.knowledge.MAX_BYTES',5)
    assert upload(client,b'123456').status_code==413
    assert client.get('/admin/knowledge').json()['articles']==[]


def test_splitting_and_page_limit(monkeypatch):
    parts,_=importer.extract(('abc def '*2000).encode(),'manual.txt','T','C')
    assert len(parts)>1 and all(len(p['content'])<=6000 and not p['enabled'] for p in parts)
    monkeypatch.setattr(importer,'MAX_PAGES',1)
    with pytest.raises(ValueError,match='páginas'):
        importer.extract(pdf_bytes(blank=True),'manual.pdf','T','C')
