"""Read-only Savant Host feedback. No state inference from dispatch responses."""
import math
from datetime import datetime, timezone
from urllib.parse import quote
import httpx
from app.savant.catalog import normalize_url, CatalogError
from app.core.diagnostics import http_status, transport_error

TEMPLATE = '/api/v1/devices/{device_id}/state'
COLLECTION = '/api/v1/states'
RELATIVE = {'set_brightness':'brightness','set_position':'position',
            'set_cool_temperature':'cool_setpoint_c','set_heat_temperature':'heat_setpoint_c',
            'set_volume':'volume'}
STATUS = {'pending':'aguardando feedback','offline':'Host desconectado',
          'unsupported':'sem suporte a feedback','no_feedback':'sem feedback recebido',
          'uninterpreted':'feedback não interpretado','reported':'reportado',
          'unavailable':'estado indisponível'}

def enabled(cat):
    op = cat.get('operations',{}).get('state',{})
    return isinstance(op,dict) and op.get('available') is True and op.get('method')=='GET' and op.get('path')==TEMPLATE

def path_for(cat, device):
    if not enabled(cat): return None
    cap=device.get('state_read')
    if not isinstance(cap,dict) or cap.get('queryable') is not True or cap.get('available') is not True: return None
    path=TEMPLATE.replace('{device_id}',quote(device['id'],safe=''))
    if cap.get('method')!='GET' or cap.get('path')!=path: return None
    return path

def model_cap(cat,device):
    if not path_for(cat,device): return None
    c=device['state_read']
    return {'queryable':True,'feedback_mapped':c.get('feedback_mapped') is True,
            'properties':[x for x in c.get('properties',[]) if isinstance(x,str)]}

def _get(http, url, token, path):
    try:
        r=http.get(normalize_url(url)+path,headers={'Authorization':'Bearer '+token,'Accept':'application/json'})
        if r.status_code!=200: raise CatalogError(http_status('API Savant (estado)',r.status_code))
        if len(r.content)>2*1024*1024: raise CatalogError('Resposta de estado acima do limite.')
        data=r.json()
        if not isinstance(data,dict): raise ValueError()
        return data
    except httpx.HTTPError as exc: raise CatalogError(transport_error('API Savant (estado)',exc)) from None
    except (ValueError,TypeError): raise CatalogError('Resposta de estado inválida.') from None

def read(cat,url,token,devices):
    """Only exact catalog paths; even collection results are filtered to requested IDs."""
    paths={d['id']:path_for(cat,d) for d in devices}
    allowed={i:p for i,p in paths.items() if p}
    if not allowed: return {}
    collection=cat['operations']['state'].get('collection',{})
    with httpx.Client(timeout=httpx.Timeout(4,connect=3),follow_redirects=False,trust_env=False) as http:
        if len(allowed)>1 and collection=={'method':'GET','path':COLLECTION}:
            data=_get(http,url,token,COLLECTION)
            rows=data.get('devices')
            if not isinstance(rows,list): raise CatalogError('Coleção de estados inválida.')
        else:
            # Do not fan out dozens of independent requests if the collection is unavailable.
            if len(allowed)>8: raise CatalogError('Consulta coletiva de estados indisponível.')
            rows=[_get(http,url,token,p) for p in allowed.values()]
    result={}
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('device_id'),str) or row['device_id'] not in allowed: continue
        i=row['device_id']
        if i in result: raise CatalogError('Estado duplicado na resposta do Savant.')
        result[i]=row
    return result

def timestamp(value):
    try:
        t=datetime.fromisoformat(value.replace('Z','+00:00'))
        return t.astimezone(timezone.utc) if t.tzinfo else None
    except (ValueError,TypeError,AttributeError): return None

def actual(row,device):
    if not isinstance(row,dict) or row.get('status')!='reported' or row.get('available') is not True or row.get('connected') is not True or row.get('feedback_received') is not True or row.get('source')!='savant_host':return {}
    state=row.get('state')
    if not isinstance(state,dict):return {}
    fields=device.get('state_read',{}).get('properties',[])
    return {k:v for k,v in state.items() if k in fields and v is not None}

def field_time(row,field,value):
    stamps=row.get('observed_fields_at')
    if not isinstance(stamps,dict):return None
    keys={'cool_setpoint_c':['cool_setpoint'],'heat_setpoint_c':['heat_setpoint'],
          'mode':[str(value)],'power':['brightness','power'],'cover':['position']}.get(field,[field])
    if field=='power' and 'mode' in row.get('state',{}):
        keys=[str(row['state']['mode'])]
    times=[timestamp(stamps.get(k)) for k in keys+[field]]
    return max((t for t in times if t is not None),default=None)

def label(d):return (str(d.get('room_name',''))+' · '+d['name']).strip(' ·')

def render_state(s):
    out=[]
    words={'on':'ligado','off':'desligado','cool':'refrigeração','heat':'aquecimento','open':'aberta','closed':'fechada'}
    for k,v in s.items():
        if k=='power':out.append(str(words.get(v,v) if isinstance(v,str) else v))
        elif k=='mode':out.append('modo '+str(words.get(v,v) if isinstance(v,str) else v))
        elif k=='brightness':out.append(f'intensidade {v}%')
        elif k=='position':out.append(f'posição {v}%')
        elif k=='volume':out.append(f'volume {v}%')
        elif k in ('cool_setpoint_c','heat_setpoint_c'):out.append(('ajuste de refrigeração ' if k.startswith('cool') else 'ajuste de aquecimento ')+f'{v:g} °C' if type(v) in (int,float) else str(v))
        elif k=='color' and isinstance(v,dict):out.append('RGBW '+ '/'.join(str(v.get(c,'?')) for c in ('red','green','blue','white')))
        elif k=='cover':out.append(str(words.get(v,v) if isinstance(v,str) else v))
        else:out.append(f'{k}: {v}')
    return ', '.join(out)

def describe(devices,rows):
    details=[]
    for d in devices:
        row=rows.get(d['id'],{}); s=actual(row,d); status=row.get('status','unavailable')
        details.append({'device':label(d),'status':'reported' if s else status if status!='reported' else 'unavailable',
                        'state':s,'observed_at':row.get('observed_at')})
    answer='Segundo o Savant Host:\n'+'\n'.join(f"• {x['device']}: "+(render_state(x['state']) if x['state'] else STATUS.get(x['status'],'estado indisponível')) for x in details)
    return answer,details

def expected(action):
    a=action['action']; v=action.get('value')
    if a in RELATIVE:return {RELATIVE[a]:v}
    if a=='turn_on':return {'power':'on'}
    if a=='turn_off':return {'power':'off'}
    if a=='set_mode_cool':return {'mode':'cool'}
    if a=='set_mode_heat':return {'mode':'heat'}
    if a=='set_color' and isinstance(v,dict):
        return {'color':{k:v[k] for k in ('red','green','blue','white')},'brightness':v['brightness']}
    return {}

def compare(cat,actions,rows,started):
    devices={d['id']:d for d in cat['devices']}
    result=[]
    for a in actions:
        d=devices.get(a['device_id'])
        if not d: continue
        row=rows.get(d['id'],{}); s=actual(row,d); want=expected(a)
        mapped=set(d.get('state_read',{}).get('properties',[]))
        if not want or not set(want)<=mapped or not path_for(cat,d):status='not_checkable'
        elif not set(want)<=s.keys():status='unavailable'
        elif not all((t:=field_time(row,k,s[k])) is not None and t>=started for k in want):status='previous'
        elif all(s[k]==v for k,v in want.items()):status='reported_match'
        else:status='reported_mismatch'
        result.append({'device':label(d),'action':a['action'],'status':status,'expected':want,'state':{k:s[k] for k in want if k in s},'observed_at':row.get('observed_at')})
    return result

def feedback_message(details):
    totals={k:sum(x['status']==k for x in details) for k in ('reported_match','reported_mismatch','previous','unavailable','not_checkable','delivery_unconfirmed')}
    lines=[]
    wording={'reported_match':'estado reportado corresponde ao pedido','reported_mismatch':'estado reportado difere do pedido','previous':'apenas estado anterior ao envio','unavailable':'sem retorno de estado utilizável','not_checkable':'sem feedback para esta ação','delivery_unconfirmed':'envio não confirmado'}
    if len(details)<=5:
        lines = [f"{x['device']}: {wording[x['status']]}" + (f" ({render_state(x['state'])})" if x.get('state') else '') for x in details]
    else:
        for k,n in totals.items():
            if n:lines.append(f'{n} de {len(details)}: {wording[k]}')
    return '. '.join(lines)+'. Feedback do Host, não confirmação física.'
