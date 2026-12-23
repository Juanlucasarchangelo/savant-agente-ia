# Impia — sessão coletiva do WhatsApp (V1)

Atualização incremental sobre Respostas Naturais V1. Extrair na raiz de savant-agente-ia, substituindo os arquivos. Não altera o banco de dados, Evolution, webhook, catálogo ou Savant Studio. Não há dependências ou migrations novas.

## Comportamento
- No modo **Conversa contínua**, a sessão é por instalação e grupo WhatsApp, não por remetente.
- Uma chamada do assistente ativa a sessão. Outros participantes autorizados podem perguntar, conversar e solicitar automação sem repetir o nome; a IA recebe até 12 mensagens recentes da sessão com remetente identificado e indicação de quem fala agora. Chamar o nome novamente não cria outra sessão.
- Cada interação relevante renova o período de 15 minutos; uma troca claramente entre terceiros pode ser observada sem resposta e não renova a sessão. Pedidos de encerramento reconhecidos encerram a sessão para o grupo. A próxima chamada inicia novo contexto.
- Mensagens recebidas quando não há sessão ativa não são usadas para abrir contexto por si só. A atualização requer chamar o assistente uma vez para começar a sessão coletiva; sessões antigas não são migradas. Não busca o histórico antigo da Evolution nem a lista de membros do grupo.
- As permissões seguem sendo avaliadas pelo identificador autenticado do remetente. O catálogo disponível para ele é filtrado individualmente; o agente não herda as permissões de quem abriu a conversa. Memórias e evidências de aprendizado permanecem separadas por usuário, inclusive quando as falas públicas são compartilhadas no contexto.
- Grupos e instalações continuam isolados. No modo de ativação obrigatória, permanece necessário chamar o assistente em cada mensagem e o histórico continua individual.
- Mensagens próximas do mesmo grupo são serializadas no processo do agente para que um turno veja os resultados do anterior. O servidor documentado usa um único processo Uvicorn; a serialização entre múltiplos workers/processos não está implementada neste patch.
- Respostas continuam sendo geradas pela IA e interpretam os estados retornados pelo Savant. O histórico técnico do monitoramento inclui a situação "Observado (sem responder)" quando aplicável.

## Teste
1. Pare o agente e extraia o pacote. Execute ` .\.venv\Scripts\python.exe -m pytest -q --tb=short `.
2. Reinicie. Confirme no painel que o modo WhatsApp é Conversa contínua.
3. Juan: "Impia, bom dia". Julio, sem chamar o nome: "Tudo bem?".
4. Juan: "Como está o Gourmet?". Julio: "Apaga". Juan: "Acende". Valide as respostas e a execução somente se for seguro acionar esses equipamentos.
5. Um participante pede para encerrar. O outro envia mensagem sem nome: não deve haver resposta. Uma nova chamada ao nome abre a sessão para todos novamente.

Os testes automatizados usam um banco de teste e simulações das integrações; validação real no seu grupo ainda é necessária.
