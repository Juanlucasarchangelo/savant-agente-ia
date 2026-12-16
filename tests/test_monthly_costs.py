from datetime import datetime, timezone
from uuid import uuid4
from app.agent.models import LabRun
from app.agent.whatsapp_models import WhatsAppRun
from test_admin_access import browser, PAYLOAD


def test_monthly_costs_history(browser):
    client, factory = browser
    url='/admin/monitoring/monthly-costs'
    assert client.get(url).status_code==401
    assert client.post('/admin/setup',json=PAYLOAD).status_code==200
    ids=[client.post('/admin/clients',json={'name':name,'slug':name.lower(),'timezone':'UTC'}).json()['client']['id'] for name in ['Alpha','Beta','Gamma','Delta']]
    year=datetime.now(timezone.utc).year-1
    result={'model':'gpt-6.2-sol','metrics':{'input_tokens':1000,'cached_tokens':500,'output_tokens':100,'total_tokens':1100}}
    def lab(cid,t,r):return LabRun(id=str(uuid4()),client_id=cid,admin_id=1,created_at=t,status='reply',message='test',result=r)
    with factory() as db:
        db.add_all([lab(ids[0],datetime(year,1,1),result) for _ in range(2001)])
        db.add(WhatsAppRun(id='b'*64,client_id=ids[0],group_jid='test@g.us',sender='123@s.whatsapp.net',created_at=datetime(year,2,1),status='accepted',message='test',result=result))
        db.add(lab(ids[0],datetime(year,2,2),{}))
        db.add(lab(ids[1],datetime(year,12,31,23,59,59),result))
        db.add(lab(ids[2],datetime(year,2,1),{}))
        db.add(lab(ids[1],datetime(year+1,1,1),result))
        db.add(lab(ids[1],datetime(year-1,12,31,23,59,59),result));db.commit()
    assert client.post('/admin/clients/'+ids[0]+'/status',json={'enabled':False}).status_code==200
    response=client.get(url,params={'year':year});assert response.status_code==200,response.text
    d=response.json();rows={r['client']:r for r in d['rows']}
    assert d['months']==list(range(1,13)) and d['timezone']=='UTC'
    jan,feb=rows['Alpha']['months'][:2]
    assert jan['count']==2001 and jan['estimated']==2001 and jan['openai_usd']==4.10205
    assert feb['count']==2 and feb['estimated']==1 and feb['openai_usd']==0.00205
    assert feb['whatsapp']==1 and feb['lab']==1
    assert rows['Alpha']['total']['openai_usd']==4.1041
    assert rows['Beta']['months'][-1]['openai_usd']==0.00205
    assert rows['Gamma']['months'][1]['openai_usd'] is None
    assert rows['Delta']['total']['openai_usd']==0
    assert d['total']['openai_usd']==4.10615 and d['total']['count']==2005
    assert d['total']['estimated']==2003 and d['total']['total_tokens']==2203300
    assert d['monthly'][1]['count']==3 and d['monthly'][1]['estimated']==1
    filtered=client.get(url,params={'year':year,'client_id':ids[0]}).json()
    assert len(filtered['rows'])==1 and filtered['total']==rows['Alpha']['total']
    assert client.get(url,params={'client_id':str(uuid4())}).status_code==404
    assert client.get(url,params={'year':year+2}).status_code==422
    assert client.get(url,params={'year':'invalid'}).status_code==422
    current=client.get(url).json()
    assert current['year']==year+1 and current['months'][-1]==datetime.now(timezone.utc).month
    assert current['total']['count']==1
    assert client.get('/').text.count('id="financeView"')==1
