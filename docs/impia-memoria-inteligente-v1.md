# Impia — Memória inteligente e sessões naturais V1

Base: ZIP do projeto enviado em 16/12/2026 + Monitoramento V3. Atualização incremental. Não inclui .env, credenciais, dados ou dependências. Não modifica contratos de execução Savant, permissões, webhook ou configurações de integração. Não requer migração.

- O modelo propõe aprendizado pessoal e temas dinâmicos; a memória utiliza a mesma tabela, com isolamento por instalação e proprietário. Gostos pessoais não são padrões de automação. O histórico recente do próprio usuário pode sustentar um pedido contextual. Correção reutiliza o tema; exclusão limpa o conteúdo e preserva a proteção contra reaprendizado automático. A exclusão da memória não apaga históricos de requisições existentes. O modelo recebe até 48 memórias por turno, priorizadas por relevância lexical, em um conjunto de até 500 registros recentes. Observações de automação mantêm a regra dos três dias.
- O plano da IA agora admite end_session. No WhatsApp, encerra sem enviar nova mensagem nem executar comandos; a sessão contínua só reabre com a ativação existente. O modo direto continua exigindo ativação. O encerramento legado continua disponível como atalho de compatibilidade; não é requisito para encerrar. No Laboratório, a próxima mensagem começa um contexto novo. Nenhuma segunda chamada à IA é necessária.
- Aprendizado: revisão/edição/exclusão de temas dinâmicos pelo painel. Conhecimento técnico: corrigida referência JavaScript inexistente na listagem; importação, aprovação, busca e recuperação de trechos permanecem. Personalidade: configuração por instalação e preferências individuais mantidas. A base técnica é consulta contextual, não treinamento de pesos do modelo.
- Validação: 167 testes automatizados aprovados na base local (incluindo 12 novos), verificação de sintaxe JS e teste de renderização isolada da lista de conhecimento. Testes sem chamadas reais aos provedores ou equipamentos. A interpretação semântica foi simulada nos testes e precisa de validação com o modelo real. Não houve teste visual em navegador real, nem implantação no servidor. Não há garantia de interpretação perfeita de toda frase; o modelo decide a intenção. Limites de memória e permissões continuam aplicados.

## Instalação
1. Pare o agente.
2. Extraia o ZIP na raiz do projeto, substituindo os arquivos indicados.
3. Execute `\.venv\Scripts\python.exe -m pytest tests -q --tb=short` (no PowerShell, utilize `.\.venv\Scripts\python.exe`).
4. Inicie normalmente; Ctrl+F5 no painel.
5. Teste uma preferência pessoal e o encerramento de uma sessão WhatsApp contínua. Consulte Aprendizado e Conhecimento técnico.
