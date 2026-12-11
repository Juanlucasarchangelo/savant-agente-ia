from datetime import datetime, timezone, timedelta
from uuid import uuid4
from app.agent.models import LabRun
from app.agent.whatsapp_models import WhatsAppRun
from test_admin_access import browser, PAYLOAD


def test_installation_costs_complete_history(browser):
    client, factory = browser
    url='/admin/monitoring/installation-costs'
    assert client.get(url).status_code==401
    assert client.post('/admin/setup',json=PAYLOAD).status_code in (200,201)
    ids=[client.post('/admin/clients',json={'name':name,'slug':name.lower(),'timezone':'UTC'}).json()['client']['id'] for name in ['Alpha','Beta','Gamma','Delta']]
    now=datetime.now(timezone.utc).replace(tzinfo=None)
    prior=now.replace(day=1)-timedelta(days=1)
    result={'model':'gpt-6.2-sol','metrics':{'input_tokens':1000,'cached_tokens':500,'output_tokens':100,'total_tokens':1100}}
    def lab(cid,t,r):return LabRun(id=str(uuid4()),client_id=cid,admin_id=1,created_at=t,status='reply',message='test',result=r)
    with factory() as db:
        db.add_all([lab(ids[0],now,result) for _ in range(2001)])
        db.add(WhatsAppRun(id='a'*64,client_id=ids[1],group_jid='test@g.us',sender='123@s.whatsapp.net',created_at=now,status='accepted',message='test',result=result))
        db.add(lab(ids[1],now,{}));db.add(lab(ids[2],now,{}));db.add(lab(ids[0],prior,result));db.commit()
    response=client.get(url);assert response.status_code==200,response.text
    rows={r['client']:r for r in response.json()['rows']}
    assert rows['Alpha']['count']==2001 and rows['Alpha']['estimated']==2001 and rows['Alpha']['openai_usd']==4.10205
    assert rows['Beta']['count']==2 and rows['Beta']['estimated']==1 and rows['Beta']['openai_usd']==0.00205
    assert rows['Gamma']['openai_usd'] is None and rows['Delta']['openai_usd']==0
    response=client.get(url,params={'period':'previous_month'});assert response.status_code==200
    rows={r['client']:r for r in response.json()['rows']}
    assert rows['Alpha']['count']==1 and rows['Alpha']['openai_usd']==0.00205 and rows['Beta']['count']==0
    assert client.get(url,params={'period':'invalid'}).status_code==422
