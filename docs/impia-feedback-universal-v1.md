# Impia · integração com feedback universal (V1)

Atualização incremental para a instalação que já recebeu Monitoramento V3 e Memória Inteligente V1. Extrair na raiz do projeto, preservando demais arquivos. Não contém .env, bancos, chaves, tokens, dependências ou dados de residência. Não altera o savant-default, Evolution, URL ou gateway de webhook. Não há migration nova.

## Instalação
1. Pare o servidor do agente antes de substituir os arquivos. Mantenha o versionamento existente.
2. Extraia o ZIP na raiz de savant-agente-ia (substituir os arquivos existentes).
3. Execute no ambiente virtual: ` .\.venv\Scripts\python.exe -m pytest -q --tb=short `
4. Inicie o servidor como de costume. No painel, em Instalações > configuração Savant, sincronize o catálogo uma vez, para habilitar o contrato novo (operations.state.available).
5. Teste no Laboratório ou WhatsApp perguntas sobre estado e um comando simples. Os testes automatizados são simulados; não executam equipamentos reais.

## Comportamento
- Se o catálogo sincronizado publica a operação universal de estado, a IA passa a utilizar o catálogo atualizado da instalação em cada turno autorizado. Uma falha na atualização impede chamadas de automação naquele turno; conversas e memória continuam possíveis. O painel mantém o último catálogo sincronizado e cenas salvas provocam atualização como antes.
- Consultas individuais usam GET /api/v1/devices/{device_id}/state na rota publicada. Consultas múltiplas usam GET /api/v1/states quando publicado; somente os dispositivos autorizados/selecionados são considerados. Nenhuma consulta aciona equipamento.
- A resposta distingue reported, pending, offline, unsupported, no_feedback, uninterpreted e indisponível. Considera valores não nulos, com origem savant_host, disponíveis, recebidos e conectados. Setpoint não é temperatura ambiente.
- Ajustes relativos são convertidos em ações absolutas após consulta de estado, validados pelo contrato e pelos limites existentes (inclusive teto de volume 70). Sem propriedade de feedback ou modo HVAC aplicável, não envia ação. Ações relativas nativas são bloqueadas no catálogo novo.
- Após envio aceito, compara propriedades relevantes e timestamps por campo. Estado anterior ao envio não é confirmação do comando. Para lotes, verifica o resultado do job antes de comparar, sem reenviar POST. No máximo duas leituras de verificação de job e duas de estado, com pausas curtas. Uma operação aceita não equivale a confirmação física. Cenas executadas registram o processamento, não uma verificação individual de suas ações.
- Cenas: mantém criação, alterações com revisão, exclusão, execução e agendamento local do Studio. Inclui consulta de detalhes por GET (sem execução), conforme contrato publicado. O catálogo permite listar as cenas. Agendamentos recorrentes sem término podem ser cenas permanentes. Ações de cena utilizam dispositivos resolvidos pelo catálogo no momento da criação, não IDs fixados no código.
- Histórico de monitoramento mantém posição e layout anteriores; mostra consulta de estado, resultado de feedback e divergências nos detalhes. Sem novas tabelas no banco.
- Laboratório e WhatsApp usam a verificação completa. O motor compartilhado mantém compatibilidade de compile_plan + dispatch para outros canais. O código de endpoint do speaker não constava no ZIP-base, portanto não foi substituído nem testado nesta entrega.
- O modo de catálogo legado sem operations.state continua funcionando da forma anterior; sincronize o catálogo atualizado para habilitar os novos recursos.

## Testes de aceitação manual sugeridos (somente após reiniciar)
- "Impia, quais luzes estão ligadas no Staff 1?"
- "Impia, o ar da adega está ligado? Qual o ajuste de temperatura?"
- "Impia, deixe o LED do Staff 1 em 40%." Observe o feedback do Host; nunca trate ausência de confirmação como falha física comprovada.
- "Impia, aumenta em 10 pontos percentuais o LED do Staff 1." O ajuste depende da leitura disponível.
- "Impia, crie uma cena chamada Encerrar expediente para apagar as luzes do Staff 1 de segunda a sexta às 19h." Somente após desejar realmente criar o agendamento; ele ficará salvo no Studio.
