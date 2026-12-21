# Impia — Respostas naturais V1

Patch incremental sobre Feedback Universal V1 (181 testes). Pare o servidor, extraia na raiz do agente e substitua os arquivos correspondentes. Não precisa atualizar dependências, banco de dados, catálogo, savant-default ou Evolution. Reinicie o agente após os testes.

## O que muda
- A consulta de estado, a comparação pós-comando e o registro técnico continuam sendo feitos pelo executor. Em vez de mostrar ao usuário a formatação técnica, uma etapa de IA recebe o resultado estruturado e a preferência individual para decidir a resposta, sem ferramentas nem autoridade de execução.
- A IA pode escolher resumir todos os equipamentos, descrever apenas exceções, usar nomes de cores e mencionar somente a informação solicitada. Não generaliza estados desconhecidos. A resposta não usa um aviso técnico repetitivo quando há feedback correspondente ao pedido.
- Em falhas, divergências e resultados indisponíveis, o backend mantém uma ressalva curta e factual. Se a segunda chamada à IA falhar, há uma resposta de contingência concisa, sem novo acionamento.
- Pedidos do tipo "quando estiver tudo desligado, só me diga que está tudo desligado" são entendidos como preferências de comunicação; o planejador usa temas individuais específicos, com evidência do próprio usuário e limite de 240 caracteres por registro. As preferências ficam visíveis em Aprendizado e são recuperadas nos próximos turnos. Não é necessário dizer palavra-chave de aprendizado.
- As duas etapas são contabilizadas na latência da IA e no uso de tokens; a segunda chamada só ocorre quando há feedback ou resultado de gerenciamento de cena. Conversas comuns continuam com uma chamada.
- Aplicado e testado nas rotas WhatsApp e Laboratório. O módulo do endpoint speaker não estava no código-base, portanto não foi alterado nem validado nesta entrega.
- Testes usam APIs e IA simuladas; a resposta exata de um modelo real depende dos estados, preferências e contexto. A integração mantém o feedback técnico no histórico do monitoramento.

## Verificação
` .\.venv\Scripts\python.exe -m pytest -q --tb=short `

No WhatsApp, teste:
1. "Impia, quando tudo estiver desligado, me diga só que está tudo desligado. Não liste todos os equipamentos."
2. "Como está o cinema?" (se realmente estiver tudo desligado nos alvos consultados, a IA resume; se algum estiver desconhecido, indica isso).
3. "Quando perguntar pela cor, use o nome da cor, não os números RGB."
4. "Qual a cor do LED do Staff 1?"

Não há respostas exatas obrigatórias. A ideia é a IA adaptar sua redação ao usuário e somente afirmar o que o retorno permite.
