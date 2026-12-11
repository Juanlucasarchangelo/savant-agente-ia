import copy
import json
import httpx
from app.agent import engine
from app.api.monitoring import estimate
from test_agent_lab import CAT, plan


def large_catalog():
    cat=copy.deepcopy(CAT)
    cat['devices']=[dict(id=f'id-{i}',name=f'Luz {i}',room_name='Sala',room_key='sala',floor='Térreo',category='light',profile='switch',actions=['turn_on','turn_off'] if i%2 else ['turn_on']) for i in range(40)]
    cat['devices'][0]['hvac']={'min_temperature':17,'max_temperature':32}
    return cat


def test_catalog_lossless_and_references_unchanged():
    cat=large_catalog(); original=copy.deepcopy(cat)
    flat=engine.flat_catalog(cat); compact=engine.compact_catalog(cat)
    assert len(engine.json_text(compact).encode())<len(engine.json_text(flat).encode())
    expanded=[dict(ref=d['ref'],name=d['name'],**compact['rooms'][d['room']],**compact['capabilities'][d['capability']]) for d in compact['devices']]
    assert expanded==flat['devices'] and cat==original
    assert all(compact[k]==flat[k] for k in ('contracts','scenes','scene_operations'))
    assert compact['devices'][0]['capability']!=compact['devices'][2]['capability']
    assert compact['devices'][1]['capability']!=compact['devices'][2]['capability']
    req,_=engine.compile_plan(cat,plan(('d4','turn_on','null')),'Ligar luz 3','request-1')
    assert req[0][0]=='/api/v1/devices/id-3/actions'


def test_small_catalog_does_not_grow():
    assert len(engine.json_text(engine.compact_catalog(CAT)).encode())<=len(engine.json_text(engine.flat_catalog(CAT)).encode())


def payload(cat, tenant, question, history=None, model='gpt-6.2-sol'):
    tok=engine.request_context.set({'_cache_partition':tenant,'historico_recente':history or [],'agora':question})
    try:return engine.build_model_payload(model,'low',cat,question)
    finally:engine.request_context.reset(tok)


def test_cache_boundary_and_tenant_scope():
    cat=large_catalog()
    first,metrics=payload(cat,'tenant-A','Acenda')
    second,_=payload(cat,'tenant-A','Apague',['histórico'])
    other,_=payload(cat,'tenant-B','Acenda')
    assert first['input'][:2]==second['input'][:2]
    assert first['input'][2]!=second['input'][2]
    assert first['input'][1]['content'][0]['prompt_cache_breakpoint']=={'mode':'explicit'}
    assert first['prompt_cache_options']=={'mode':'explicit','ttl':'30m'}
    assert first['prompt_cache_key']==second['prompt_cache_key']!=other['prompt_cache_key']
    assert 'tenant-A' not in json.dumps(first)
    assert metrics['catalog_bytes']<metrics['catalog_original_bytes']
    restricted=copy.deepcopy(cat);restricted['devices']=restricted['devices'][:1]
    reduced,_=payload(restricted,'tenant-A','Acenda')
    data=json.loads(reduced['input'][1]['content'][0]['text'])['catalog']
    assert len(data['devices'])==1 and 'Luz 39' not in json.dumps(data)
    custom,_=payload(cat,'tenant-A','Acenda',model='other-model')
    assert 'prompt_cache_options' not in custom and 'prompt_cache_key' not in custom
    assert 'prompt_cache_breakpoint' not in custom['input'][1]['content'][0]


def test_single_model_request_and_usage(monkeypatch):
    real=httpx.Client; calls=[]
    response_plan={**plan(('d1','turn_on','null')),'learning':[],'scene_config_json':''}
    def handler(req):
        calls.append(req)
        assert req.headers['authorization']=='Bearer key'
        body=json.loads(req.content)
        assert body['store'] is False and body['reasoning']=={'effort':'low'}
        assert body['text']['format']['schema']==engine.PLAN_SCHEMA
        return httpx.Response(200,json={'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(response_plan)}]}], 'usage':{'input_tokens':3000,'output_tokens':60,'total_tokens':3060,'input_tokens_details':{'cached_tokens':1000,'cache_write_tokens':1500,'cache_write_tokens_details':{'ttl_30m_tokens':1500,'ttl_12h_tokens':0}},'output_tokens_details':{'reasoning_tokens':0}}})
    monkeypatch.setattr(engine.httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    ctx=engine.request_context.set({'_cache_partition':'tenant-a'})
    try:p,m=engine.model_plan('key','gpt-6.2-sol','low',large_catalog(),'Acenda')
    finally:engine.request_context.reset(ctx)
    assert p==response_plan and len(calls)==1
    assert m['cache_write_tokens']==1500 and m['cached_tokens']==1000 and m['cache_write_30m_tokens']==1500
    assert m['catalog_bytes']<m['catalog_original_bytes']
    assert estimate('gpt-6.2-sol',m)==0.00545


def test_cache_write_pricing_and_incomplete_usage():
    m={'input_tokens':3000,'cached_tokens':1000,'output_tokens':100,'cache_write_tokens':1000,'cache_write_30m_tokens':500,'cache_write_12h_tokens':500,'cache_write_tracking':1}
    assert estimate('gpt-6.2-sol',m)==0.00685
    assert estimate('gpt-6.2-sol',{**m,'cache_write_tokens':None}) is None
    assert estimate('gpt-6.2-sol',{**m,'cache_write_tokens':3000}) is None
    assert estimate('gpt-6.2-sol',{**m,'cache_write_30m_tokens':None,'cache_write_12h_tokens':None})==0.0056
