<div align="center">
  <img src="https://media.giphy.com/media/Ll22OhMLAlVDb8UQWe/giphy.gif" width="120" alt="Animação de apresentação"/>
  <h1>🤖 Savant Agente IA</h1>
  <p>Plataforma de inteligência artificial para automação, integração de sistemas e controle de ambientes através da linguagem natural.</p>

  <a href="https://www.youtube.com/@ArchaniaSolum" target="_blank" rel="noopener noreferrer">
    <img src="https://img.shields.io/static/v1?message=Youtube&logo=youtube&label=&color=FF0000&logoColor=white&style=for-the-badge" height="35" alt="YouTube"/>
  </a>
  <a href="https://www.instagram.com/webarchangelo/" target="_blank" rel="noopener noreferrer">
    <img src="https://img.shields.io/static/v1?message=Instagram&logo=instagram&label=&color=E4405F&logoColor=white&style=for-the-badge" height="35" alt="Instagram"/>
  </a>
  <a href="https://www.twitch.tv/zudokan_original" target="_blank" rel="noopener noreferrer">
    <img src="https://img.shields.io/static/v1?message=Twitch&logo=twitch&label=&color=9146FF&logoColor=white&style=for-the-badge" height="35" alt="Twitch"/>
  </a>
  <a href="https://www.linkedin.com/in/juan-lucas-archangelo-061035180/" target="_blank" rel="noopener noreferrer">
    <img src="https://img.shields.io/static/v1?message=LinkedIn&logo=linkedin&label=&color=0077B5&logoColor=white&style=for-the-badge" height="35" alt="LinkedIn"/>
  </a>
</div>

---

## 📖 Visão Geral

O Savant Agente IA é uma aplicação desenvolvida em Python para conectar modelos de inteligência artificial a sistemas de automação Savant. A plataforma interpreta solicitações em linguagem natural, consulta o catálogo de equipamentos de cada instalação, valida as ações permitidas e encaminha os comandos ao Savant Studio.

O sistema possui um painel administrativo web e integração com grupos do WhatsApp através da Evolution API. Aceita mensagens de texto e áudio, mantém contexto de conversa e aprende preferências individuais de comunicação e automação.

Uma única aplicação pode gerenciar diversas instalações, mantendo seus catálogos, configurações, usuários, permissões, memórias e históricos separados. O agente é independente do n8n e utiliza uma API externa do Savant Studio para executar comandos.

A documentação interativa da API local está disponível em `http://127.0.0.1:8000/docs`, no ambiente de desenvolvimento.

---

## 🎯 Objetivos

- Simplificar o controle de ambientes por linguagem natural.
- Centralizar a administração de múltiplas instalações.
- Personalizar a experiência de cada usuário com aprendizado persistente.
- Integrar dispositivos e cenas através de contratos de ação do catálogo Savant.
- Monitorar desempenho, consumo de tokens e custos operacionais por instalação.
- Preservar permissões, isolamento de dados e segurança das credenciais.

## 🚀 Tecnologias Utilizadas

<div align="left">
  <img src="https://cdn.jsdelivr.net/gh/devicons/devicon/icons/python/python-original.svg" height="35" alt="Python" />
  <img width="12" />
  <img src="https://cdn.jsdelivr.net/gh/devicons/devicon/icons/fastapi/fastapi-original.svg" height="35" alt="FastAPI" />
  <img width="12" />
  <img src="https://cdn.jsdelivr.net/gh/devicons/devicon/icons/mysql/mysql-original.svg" height="35" alt="MySQL" />
  <img width="12" />
  <img src="https://cdn.jsdelivr.net/gh/devicons/devicon/icons/sqlalchemy/sqlalchemy-original.svg" height="35" alt="SQLAlchemy" />
  <img width="12" />
  <img src="https://cdn.jsdelivr.net/gh/devicons/devicon/icons/html5/html5-original.svg" height="35" alt="HTML5" />
  <img width="12" />
  <img src="https://cdn.jsdelivr.net/gh/devicons/devicon/icons/css3/css3-original.svg" height="35" alt="CSS3" />
  <img width="12" />
  <img src="https://cdn.jsdelivr.net/gh/devicons/devicon/icons/javascript/javascript-original.svg" height="35" alt="JavaScript" />
  <img width="12" />
  <img src="https://cdn.jsdelivr.net/gh/devicons/devicon/icons/pytest/pytest-original.svg" height="35" alt="Pytest" />
</div>

| Tecnologia | Finalidade |
|---|---|
| Python 3.14 | Backend (ambiente validado: 3.14.10) |
| FastAPI / Uvicorn | API, painel administrativo e gateway HTTP |
| MySQL / PyMySQL | Persistência de dados |
| SQLAlchemy / Alembic | ORM e migrações |
| Pydantic | Configuração e validação de dados |
| HTTPX / JSON Schema | Integrações HTTP e validação dos contratos de ação |
| Cryptography | Proteção das credenciais armazenadas |
| HTML, CSS e JavaScript | Interface administrativa sem etapa de build Node.js |
| OpenAI Responses API | Interpretação, planejamento e respostas do agente |
| Groq | Transcrição de áudio |
| Evolution API | Recebimento e envio de mensagens WhatsApp |
| Savant Studio | Catálogo e execução de automação |
| Cloudflare Tunnel | Exposição restrita do webhook para testes externos |
| PyPDF | Importação de documentos técnicos |
| Pytest | Testes automatizados |

---

## 🚀 Funcionalidades

- [x] Cadastro e gerenciamento de instalações.
- [x] Acesso administrativo autenticado e proteção contra tentativas excessivas de login.
- [x] Sincronização do catálogo de equipamentos, ambientes e ações.
- [x] Controle por linguagem natural de iluminação, climatização, áudio, vídeo e outros equipamentos compatíveis com o catálogo.
- [x] Planejamento de ações individuais e compostas, incluindo execução em lote quando suportada.
- [x] Criação, alteração, execução e exclusão de cenas próprias, conforme operações disponíveis no Savant Studio.
- [x] Personalidade por instalação e aprendizado de preferências individuais.
- [x] Memória de conversas e preferências persistentes.
- [x] Cadastro de usuários e permissões por instalação, ambiente e equipamento.
- [x] Base de conhecimento técnico compartilhada, com aprovação e importação de PDF/TXT.
- [x] Integração com grupos WhatsApp por texto e áudio recebido; respostas em texto.
- [x] Modos de ativação direta e conversa contínua.
- [x] Webhook autenticado, filtragem de grupos e proteção contra duplicidade.
- [x] Laboratório para testes reais de automação.
- [x] Monitoramento de histórico, transcrições, latência, resultados, tokens e cache.
- [x] Dashboard com estimativas de custo OpenAI por instalação e período.
- [ ] Controle operacional completo de ativação/desativação da instalação.
- [ ] Conclusão da auditoria de segurança complementar e preparação da implantação em produção.

---

## 🏗️ Arquitetura

```mermaid
flowchart LR
    WA[WhatsApp] <--> EV[Evolution API]
    EV --> CF[Cloudflare Tunnel]
    CF --> GW[Gateway local :8001]
    GW --> API[FastAPI local :8000]
    ADM[Painel administrativo local] --> API
    API <--> DB[(MySQL)]
    API <--> AI[OpenAI]
    API <--> GR[Groq - transcrição]
    API <--> SV[Savant Studio]
    SV --> DEV[Equipamentos]
    API --> EV
```

O gateway público encaminha exclusivamente o webhook de WhatsApp para a aplicação principal. O painel administrativo permanece local. O agente interpreta a solicitação, valida ações contra o catálogo e permissões, envia os comandos e registra o resultado. A aceitação pela API não equivale à confirmação do estado físico do equipamento.

### Estrutura do projeto

```text
savant-agente-ia/
├── app/
│   ├── accounts/       # Contas administrativas
│   ├── agent/          # Planejamento, personalidade e execução
│   ├── api/            # Endpoints administrativos e integrações
│   ├── channels/       # Gateway restrito do WhatsApp
│   ├── clients/        # Instalações
│   ├── core/           # Configurações da aplicação
│   ├── database/       # Conexão com MySQL
│   ├── knowledge/      # Conhecimento técnico
│   ├── memory/         # Aprendizado e memória
│   ├── savant/         # Integração e catálogo
│   ├── users/          # Permissões individuais
│   ├── web/            # Interface administrativa e arquivos estáticos
│   └── main.py         # Aplicação FastAPI
├── migrations/        # Migrações Alembic
├── tests/             # Testes automatizados
├── secrets/           # Chave local (gerada em uso; não versionar)
├── .env.example       # Modelo de configuração
├── .env               # Configuração privada (não versionar)
├── alembic.ini
├── requirements.txt
└── README.md
```

---

## 📦 Instalação

### Pré-requisitos

- Windows 11 e PowerShell.
- Python 3.14, Git e MySQL Server instalado e em execução.
- HeidiSQL ou outro cliente MySQL (opcional).
- Cloudflared, para receber mensagens da Evolution API externa.
- Acesso a um Savant Studio funcional e suas credenciais, à OpenAI, à Evolution API e ao Groq para áudio.

### 1. Clonar o repositório

```powershell
# Substitua pela URL real do repositório Git do projeto
$repo = Read-Host 'URL do repositório Git'
git clone $repo savant-agente-ia
cd savant-agente-ia

# Confirme a instalação do Python
python --version

# Crie e ative o ambiente virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Instale as dependências fixadas, se o lock estiver presente
if (Test-Path requirements.lock) {
    python -m pip install -r requirements.lock
} else {
    python -m pip install -r requirements.txt
}

# Confira a consistência das dependências
python -m pip check
```

Se o PowerShell bloquear a ativação, utilize apenas na sessão atual e conforme a política da organização:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

### 2. Configurar o MySQL

Com o serviço MySQL iniciado, abra o HeidiSQL ou conecte-se pelo terminal (se o cliente `mysql` estiver no PATH):

```powershell
mysql -u root -p
```

Execute no console SQL:

```sql
CREATE DATABASE IF NOT EXISTS savant_agente_ia
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- Recomendado: uma conta dedicada à aplicação.
-- Substitua a senha abaixo por uma senha forte e exclusiva.
CREATE USER 'savant_app'@'127.0.0.1' IDENTIFIED BY 'SUBSTITUA_POR_SENHA_FORTE';
GRANT ALL PRIVILEGES ON savant_agente_ia.* TO 'savant_app'@'127.0.0.1';
```

Para uma instalação já existente, não recrie o usuário nem o banco. Utilize as credenciais atuais. Saia do console SQL com `exit`.

### 3. Configurar variáveis de ambiente

```powershell
# Crie o .env apenas se ele ainda não existir
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Exemplo de configuração local:

```dotenv
APP_NAME=Savant Agente IA
APP_VERSION=0.1.0
APP_ENV=development
APP_HOST=127.0.0.1
APP_PORT=8000
APP_DEBUG=false

DB_HOST=127.0.0.1
DB_PORT=3306
DB_NAME=savant_agente_ia
DB_USER=savant_app
DB_PASSWORD="SUBSTITUA_PELA_SENHA_REAL"

OPENAI_API_KEY=
REDIS_URL=redis://127.0.0.1:6379/0
EVOLUTION_API_URL=
EVOLUTION_API_KEY=
GROQ_API_KEY=
```

As credenciais operacionais da OpenAI, do Savant Studio, da Evolution e do Groq são cadastradas no painel administrativo. As variáveis correspondentes constam no modelo de configuração, mas não substituem o cadastro no painel. Redis consta nas dependências e na configuração; não é necessário iniciar um servidor Redis para o fluxo local atual, que utiliza MySQL.

O valor `APP_VERSION` acima corresponde ao modelo de configuração existente; não representa uma publicação oficial da versão 1.0.

### 4. Executar as migrações

```powershell
python -m alembic upgrade head
python -m alembic current
```

Execute as migrações antes de iniciar os servidores e após atualizações que incluam novas migrações. Não apague o banco ao atualizar.

---

## ▶️ Rodar o projeto localmente

Com o MySQL em execução, abra três terminais PowerShell na raiz do projeto. Os terminais 1 e 2 precisam do ambiente virtual ativado. O terminal 3 só é necessário para receber eventos externos do WhatsApp.

### Terminal 1 — Servidor principal

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

| Endereço | Finalidade |
|---|---|
| http://127.0.0.1:8000 | Painel administrativo |
| http://127.0.0.1:8000/docs | Swagger (desenvolvimento) |
| http://127.0.0.1:8000/health | Saúde do processo |
| http://127.0.0.1:8000/ready | Disponibilidade do MySQL |

### Terminal 2 — Gateway WhatsApp

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.channels.webhook_gateway:app --host 127.0.0.1 --port 8001
```

O gateway não possui painel ou documentação pública. A ausência de uma página inicial na porta 8001 é esperada.

### Terminal 3 — Cloudflare Tunnel

Se ainda não estiver instalado:

```powershell
winget install --id Cloudflare.cloudflared -e
```

Abra um novo terminal após a instalação, se necessário. Inicie o túnel:

```powershell
cloudflared --version
cloudflared tunnel --url http://127.0.0.1:8001
```

Copie a URL HTTPS `https://<subdominio>.trycloudflare.com` apresentada no terminal. O túnel deve apontar **exclusivamente para a porta 8001**, nunca para o servidor administrativo 8000.

A URL de um Quick Tunnel pode mudar quando ele é reiniciado. Mantenha-o aberto durante atualizações dos servidores Python para preservar a URL enquanto a sessão continuar disponível.

---

## ⚙️ Configuração inicial pelo painel

1. Acesse `http://127.0.0.1:8000` e cadastre o administrador no primeiro acesso.
2. Em **Inteligência artificial**, configure a chave OpenAI, o ID de um modelo disponível na conta e o esforço de raciocínio compatível.
3. Em **Instalações**, crie uma instalação com nome, identificador e fuso horário (por exemplo, `America/Sao_Paulo`).
4. Abra **Configurar → Conexão com Savant Studio** e informe a URL base da API e o token Bearer.
5. Em **Catálogo de automação**, utilize **Testar e sincronizar**. Confira os ambientes, equipamentos e ações disponíveis.
6. Configure a personalidade e, se necessário, os usuários e permissões.
7. Use o **Laboratório** para testar comandos em um ambiente controlado. Ele pode executar ações reais.
8. Configure o WhatsApp somente após validar a IA e o catálogo.

O status “Aguardando configuração” da lista de instalações ainda não representa o controle operacional efetivo. Na versão atual, a habilitação do WhatsApp depende da configuração do próprio canal.

## 💬 Integração com WhatsApp

### Configurar a instalação

Em **Instalações → Configurar → WhatsApp**, informe:

- URL base da Evolution API e nome da instância conectada.
- Chave da Evolution API.
- Nome do assistente (configurável).
- IDs dos grupos autorizados, terminados em `@g.us`.
- Chave Groq para transcrição de áudio.
- Token exclusivo do webhook.
- Modo de interação e habilitação do canal.

Para gerar um token forte localmente, em um terminal com Python:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Guarde o token com segurança. Ele deverá ser o mesmo no painel e no cabeçalho da Evolution API. Não publique o resultado em logs ou no Git.

### Configurar o webhook da Evolution

Utilize o Postman ou outro cliente HTTP. Antes de substituir um webhook existente, faça backup da configuração anterior e confira se outra automação depende dele.

```http
POST https://<evolution-host>/webhook/set/<instancia>
Content-Type: application/json
apikey: <CHAVE_EVOLUTION>
```

Corpo JSON:

```json
{
  "webhook": {
    "enabled": true,
    "url": "https://<subdominio>.trycloudflare.com/webhooks/whatsapp/<UUID_DA_INSTALACAO>",
    "headers": {
      "X-Savant-Webhook-Token": "<TOKEN_CONFIGURADO_NO_PAINEL>"
    },
    "byEvents": false,
    "base64": false,
    "events": ["MESSAGES_UPSERT"]
  }
}
```

Substitua os marcadores pelos valores reais. Use o UUID da instalação, não seu identificador textual (slug). A URL pode ser consultada nas configurações de WhatsApp. O formato acima corresponde à integração Evolution utilizada no projeto; outras versões podem exigir adaptação.

### Modos de interação

| Modo | Comportamento |
|---|---|
| Direto | Exige uma chamada reconhecida pelo nome do assistente a cada solicitação. |
| Contínuo | Permite continuidade da conversa por usuário e grupo, com janela de contexto de 15 minutos e até quatro registros recentes consultados. |

Para encerrar uma conversa contínua, envie por texto, substituindo o nome pelo assistente configurado:

```text
Impia, encerre a conversa.
```

O modo direto não envia mensagens comuns à OpenAI. Áudios podem ser transcritos pelo Groq antes da decisão de ativação. A regra de reconhecimento ainda possui limitações para determinadas expressões de saudação; iniciar diretamente pelo nome é a forma mais confiável atualmente.

---

## 🧪 Testes e manutenção

```powershell
# Ativar ambiente virtual
.\.venv\Scripts\Activate.ps1

# Executar toda a suíte
python -m pytest -q --tb=short

# Executar com detalhamento
python -m pytest -v --tb=short

# Verificar dependências
python -m pip check
python -m pip list --format=freeze

# Conferir migrações
python -m alembic current
python -m alembic heads
python -m alembic history
```

Última execução confirmada no ambiente Windows em 11/12/2026: **144 testes aprovados em 21 segundos**. Essa contagem é uma referência histórica, não uma exigência para versões futuras. Testes automatizados não substituem a validação das integrações reais.

Com o servidor principal rodando, em outro terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/ready
```

O primeiro endpoint verifica o processo; o segundo testa a conexão com o MySQL. Nenhum deles confirma conectividade com Savant, Evolution ou OpenAI.

### Atualizar uma instalação existente

1. Pare os servidores Python com `Ctrl + C` e mantenha o Cloudflare aberto, se ainda precisar da URL atual.
2. Faça backup do banco e da chave de criptografia local antes de alterações relevantes.
3. Extraia os arquivos da atualização na raiz do projeto ou aplique a versão correspondente do Git.
4. Se houver alteração nas dependências, instale-as conforme o procedimento de instalação.
5. Se houver novas migrações, execute `python -m alembic upgrade head`.
6. Execute os testes e reinicie os servidores conforme os comandos acima.
7. Para atualizações da interface, pressione `Ctrl + F5` no navegador.

### Encerrar o ambiente

Use `Ctrl + C` nos terminais dos servidores. Encerre também o Cloudflare se não precisar mais receber eventos externos. Não é necessário excluir a `.venv`, o banco ou suas configurações.

---

## 🔒 Segurança e backup

- Não versionar `.env`, `.venv`, `secrets/`, credenciais, logs privados ou backups.
- Preservar a chave `secrets/savant-token.key` junto com o backup protegido do banco: credenciais criptografadas dependem dela.
- Não expor a porta 8000 à internet. A administração está restrita ao ambiente de desenvolvimento local.
- Utilizar tokens exclusivos por instalação e grupos explicitamente autorizados.
- Não armazenar dados privados de clientes na base de conhecimento compartilhada.
- Não utilizar a instalação de desenvolvimento como ambiente público de produção sem revisão de autenticação, infraestrutura e segurança.
- Transcrições de áudio ignorado podem ser armazenadas no histórico; restringir seu acesso e definir política de retenção adequada.

Exemplo de backup do banco utilizando `mysqldump` disponível no PATH (utilize o usuário correto e mantenha o arquivo fora do repositório):

```powershell
$backup = Join-Path $env:USERPROFILE 'savant-backups'
New-Item -ItemType Directory -Force -Path $backup | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
mysqldump -h 127.0.0.1 -u savant_app -p --single-transaction --no-tablespaces --result-file="$backup\savant-$stamp.sql" savant_agente_ia
```

Proteja o backup e a cópia da chave local com controle de acesso e armazenamento criptografado. Não compartilhe esses arquivos.

---

## Observação

Este projeto depende de serviços externos para o funcionamento integral: Savant Studio para execução de automação, OpenAI para interpretação, Evolution API para WhatsApp e Groq para transcrição. O MySQL precisa estar acessível para a persistência da aplicação.

Os comandos disponíveis dependem do catálogo sincronizado e das permissões da instalação. Não há leitura física geral de estado dos equipamentos implementada nesta aplicação. Limites de segurança, incluindo o teto de volume de 70, devem ser respeitados. O sistema não deve interpretar uma resposta de aceitação como comprovação de que o equipamento mudou fisicamente.

Os custos apresentados no dashboard são estimativas calculadas com base nos registros de uso e não substituem a fatura oficial dos fornecedores. A base de conhecimento não autoriza ações fora do catálogo.

A implantação em VPS, a revisão final de segurança e o controle operacional de status das instalações ainda estão pendentes. Este README descreve a execução local atual, não um procedimento de implantação em produção.
