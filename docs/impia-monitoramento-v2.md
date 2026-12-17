# Impia — Central de monitoramento V2

Atualização incremental sobre o projeto de 16/12/2026 com Watchdog V1 aplicado.
Extraia na raiz do projeto com o agente parado; preserve as configurações existentes.

## Interface
- Resumo das verificações, serviços com problema e mensagens pendentes.
- Cartões por instalação e infraestrutura, detalhes técnicos recolhíveis, histórico de incidentes separado do histórico de solicitações e consumo.
- Verificar agora: executa os mesmos testes de leitura do monitor periódico, sob autenticação administrativa local e validação de origem. Não aceita destinos arbitrários. Não dispara comandos Savant nem mensagens WhatsApp.
- Abrir configuração: usa a tela de integração existente, sem salvar mudanças automaticamente.
- A leitura automática continua a cada 30 segundos; a tela atualiza a cada 15 segundos quando aberta. Uma verificação manual concorrente ou concluída nos últimos 5 segundos não inicia outra rodada.
- O histórico permanece no SQLite já utilizado pela V1; não há migração de esquema.

## Limites
A sessão aberta da Evolution e a configuração correta do webhook não comprovam sincronização ponta a ponta. O catálogo Savant verifica acesso ao endpoint, não o estado físico dos equipamentos. Uma falha DNS não identifica sozinha se o endereço expirou, se o resolvedor falhou ou se houve outro problema de infraestrutura. O sistema continua a verificar e registrar o retorno da comunicação. Não força reconexão da Evolution, não reinicia Cloudflare e não reexecuta comandos. Administração de processos remotos exige integração local autorizada independente do túnel indisponível. Nenhum endereço, webhook ou credencial é modificado por esta atualização.

## Validação
154 testes Python aprovados no ambiente de desenvolvimento com dependências de teste; sintaxe JavaScript validada com node --check. Falta validação visual e das conexões reais na instalação.
