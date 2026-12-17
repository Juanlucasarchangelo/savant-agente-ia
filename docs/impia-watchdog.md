# Impia Watchdog — etapa 1

Patch incremental para o ZIP `savant-agente-ia(1).zip` de 16/12/2026. Extraia na raiz do projeto existente, preservando `.env`, `secrets/`, banco MySQL e demais arquivos. Faça backup antes. Não há migração Alembic nem dependências novas.

## Instalação e validação

1. Pare apenas o processo FastAPI principal (porta 8000), extraia o ZIP na raiz e execute os testes no ambiente virtual existente: `python -m pytest -q`.
2. Reinicie o processo principal com o comando habitual. Na instalação local documentada: `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.
3. No painel, abra Monitoramento → Saúde da comunicação — Watchdog. A primeira rodada é iniciada no startup; a tabela é atualizada a cada 15 segundos quando a aba está aberta.
4. Confira a API Savant, Evolution, configuração do webhook, gateway local e MySQL. Envie uma mensagem normal pelo WhatsApp para confirmar a entrega real (não precisa executar um equipamento).

## Comportamento e limites

- O processo principal roda uma verificação a cada 30 segundos, sem IA. Rodadas demoradas não se sobrepõem; podem ultrapassar 30 segundos. Usar um único worker Uvicorn, como no README original; não habilitar múltiplos workers para este watchdog.
- O gateway é verificado localmente na porta 8001 pela resposta 404 esperada na raiz; isso não valida a entrega externa, a rota autenticada nem o túnel público.
- A API Savant usa somente GET autenticado do catálogo; status e tipo de conteúdo são verificados, sem ler/validar o catálogo inteiro nem alterá-lo. Erros de transporte usam a classificação de diagnóstico existente.
- A Evolution usa somente consultas de estado e configuração já utilizadas pelo diagnóstico manual. O estado open não comprova sincronização de entrada. Não são enviados eventos artificiais ou mensagens de teste; nenhum equipamento é acionado.
- O histórico usa SQLite em `data/watchdog.sqlite3`, separado do MySQL. A primeira falha observada inicia um registro; três falhas consecutivas elevam o estado a Falha. Uma nova resposta válida encerra o incidente. Uma configuração suspensa não conta como recuperação. A duração registrada é observada, não necessariamente a duração real da interrupção. A interface lista os 100 incidentes mais recentes; o arquivo mantém os demais.
- A leitura de tráfego utiliza WhatsAppRun existente: último evento aceito pelo filtro, último evento que obteve resposta enviada (horário de recebimento desse evento, não horário exato de envio) e registros em processamento por mais de cinco minutos. Ausência de tráfego não gera incidente automaticamente.
- O painel distingue verificações sem atualização por mais de 90 segundos. Se o agente inteiro parar, o watchdog interno também para; monitoramento externo e alertas independentes são uma etapa posterior.
- Não há reconexão de sessão, reinicialização de serviços, alteração de DNS, webhook ou repetição automática de comandos. A recuperação nesta etapa é observada por novas verificações; não é uma correção automática do provedor.
- O código recebido usa MySQL; Redis não é uma dependência de execução comprovada neste fluxo. Não se apresenta um indicador de Redis/PostgreSQL sem confirmação de uso.
- A causa das falhas anteriores não pode ser confirmada sem logs do servidor e da Evolution daquele período. Falhas menores que o intervalo de observação podem passar despercebidas.

## Arquivos

`app/main.py`, `app/api/monitoring.py`, `app/monitoring/watchdog.py`, `app/web/admin.html`, `app/web/static/admin.js`, `tests/test_watchdog.py`, `docs/impia-watchdog.md`.

## Testes executados

152 testes aprovados na suíte local (incluindo 4 novos testes do watchdog). JavaScript validado com `node --check`. Não houve teste contra as instalações reais, nem implantação.
