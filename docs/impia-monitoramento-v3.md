# Monitoramento V3

- Histórico, filtros, indicadores e detalhes restaurados à organização anterior ao Watchdog.
- Saúde da comunicação e incidentes ao final da página.
- Erros de diagnóstico são apresentados somente no bloco correspondente.
- Rotas administrativas de diagnóstico incluídas no pacote, mantendo autenticação e restrição local.
- Arquivos estáticos com versão incrementada.

Instalação: parar o agente, extrair na raiz do projeto, reiniciar o agente e recarregar a página. Nenhuma mudança de webhook, credenciais, configurações ou banco.

Validação: 155 testes aprovados no ambiente de desenvolvimento; sintaxe JavaScript e ordem dos blocos verificadas. O HTTP 404 não foi reproduzido no ambiente de testes; se persistir, verificar qual versão do servidor está atendendo o painel. Esta atualização não corrige o DNS externo do Savant.
