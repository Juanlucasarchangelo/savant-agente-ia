from uuid import uuid4
from app.agent import engine, personality
from app.savant import catalog
from app.api import whatsapp as wa
from test_admin_access import browser, PAYLOAD
from test_savant_integration import local_key
from test_whatsapp import setup, event, TOKEN
from test_agent_lab import CAT, plan


def test_profile_isolation_and_auth(browser):
    client, _ = browser
    fake = str(uuid4())
    assert client.get(f'/admin/clients/{fake}/personality').status_code == 401
    client.post('/admin/setup', json=PAYLOAD)
    def create(slug):
        return client.post('/admin/clients',json={'name':slug,'slug':slug,'timezone':'UTC'}).json()['client']['id']
    one,two=create('alpha'),create('beta')
    p=f'/admin/clients/{one}/personality'
    assert client.get(p).json()=={'tone':'natural','length':'concise','assistant':'Savant'}
    assert client.post(p,json={'tone':'formal','length':'detailed'},headers={'Origin':'https://evil.example'}).status_code==403
    assert client.post(p,json={'tone':'arbitrary','length':'concise'}).status_code==422
    assert client.post(p,json={'tone':'formal','length':'detailed'}).json()['tone']=='formal'
    assert client.get(p).json()['length']=='detailed'
    assert client.get(f'/admin/clients/{two}/personality').json()['tone']=='natural'
    assert client.get(f'/admin/clients/{fake}/personality').status_code==404


def test_shared_style_lab_and_whatsapp(browser,local_key,monkeypatch):
    client,_,cid,_,_=setup(browser,monkeypatch)
    assert client.post(f'/admin/clients/{cid}/personality',json={'tone':'formal','length':'balanced'}).status_code==200
    contexts=[]; sent=[]; calls=[]
    def model(*args):
        contexts.append(engine.request_context.get())
        return {**plan(('d1','turn_on','null')), 'reply':'Vou acender a luz da Sala.'},{'total_tokens':20}
    monkeypatch.setattr(engine,'model_plan',model)
    monkeypatch.setattr(engine,'dispatch',lambda *a: (calls.append(a) or ('accepted','Pronto, encaminhei o pedido ao Savant.')))
    monkeypatch.setattr(wa,'evolution',lambda *a: sent.append(a[-1]))
    lab=client.post('/admin/lab/run',json={'client_id':cid,'request_id':str(uuid4()),'message':'Acenda a luz'})
    assert lab.status_code==200,lab.text
    assert lab.json()['reply']=='Vou acender a luz da Sala.'
    assert client.post(f'/webhooks/whatsapp/{cid}',json=event(),headers={'X-Savant-Webhook-Token':TOKEN}).status_code==202
    assert len(contexts)==len(calls)==2 and len(sent)==1
    assert contexts[0]['personalidade']==contexts[1]['personalidade']==personality.presentation({'tone':'formal','length':'balanced'})
    assert contexts[0]['nome_assistente']==contexts[1]['nome_assistente']=='Savant'
    assert sent[0]['text'].endswith('Vou acender a luz da Sala.')
    assert engine.request_context.get() is None


def test_status_and_schedule_preserved():
    style={'tone':'friendly','length':'detailed'}
    assert personality.format_confirmation('Pronto, a cena foi criada. Agendamento: 08:00.','scene_saved',style)=='Certo, a cena foi criada. Agendamento: 08:00.'
    error='Não consegui confirmar o envio. Confira antes de repetir.'
    assert personality.format_confirmation(error,'unknown',style)==error


def test_personalized_confirmation_only_on_acceptance():
    style={'tone':'friendly','length':'detailed'}
    draft={'kind':'actions','reply':'Pode deixar, vou apagar as luzes da Reunião Inferior.'}
    assert personality.format_confirmation('Pronto, encaminhei o pedido ao Savant.','accepted',style,plan=draft)==draft['reply']
    for status in ('partial','unknown','rejected','blocked'):
        assert personality.format_confirmation('Aviso real do sistema.',status,style,plan=draft)=='Aviso real do sistema.'
    assert 'liguei' not in personality.format_confirmation('Pronto, encaminhei o pedido ao Savant.','accepted',style,plan={'kind':'actions','reply':'Já liguei tudo.'}).lower()


def test_free_action_reply_without_required_description():
    style={'tone':'friendly','length':'detailed'}
    for kind in ('actions','scene'):
        for draft in ('Fechado!', 'Pode deixar comigo.', 'Boa, aproveita o ambiente!', 'Claro, Juan.', 'Tranquilo 😊'):
            assert personality.format_confirmation('Pronto, encaminhei o pedido ao Savant.','accepted',style,plan={'kind':kind,'reply':draft})==draft
    assert personality.format_confirmation('Aviso real.','partial',style,plan={'kind':'actions','reply':'Fechado!'})=='Aviso real.'
    for draft in ('', 'Já acendi tudo.'):
        assert personality.format_confirmation('Pronto, encaminhei o pedido ao Savant.','accepted',style,plan={'kind':'actions','reply':draft})=='Solicitação aceita pelo sistema.'

def test_prompt_allows_free_conversation_in_action_reply():
    prompt=engine.INSTRUCTIONS
    assert 'Escolha livremente o que dizer' in prompt
    assert 'não é necessário repetir o comando' in prompt
    assert 'descrevendo a ação que será solicitada' not in prompt
    assert 'Vou apagar as luzes da Reunião Inferior' not in prompt
    assert 'Não afirme execução física' in prompt
    assert 'Preferências individuais de tratamento têm prioridade' in prompt
