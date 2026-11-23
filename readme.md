Trabalho Prático - Sistemas DistribuídosQuiz OnlineProjeto desenvolvido para a disciplina de Sistemas Distribuídos (DIN6920) pelos alunos:Caetano Vendrame Mantovani (RA: 135846)Lorenzo Henrique Zanetti (RA: 133076)Vitor da Rocha Machado (RA: 132769)Este projeto é uma aplicação em Python para um jogo de perguntas e respostas (tema: Twenty One Pilots) com arquitetura distribuída (REST), banco de dados PostgreSQL e balanceamento de carga HTTP Round-Robin.RequisitosPython 3.10+PostgreSQL 15 (executado via Docker)Docker e Docker ComposeAgente Ngrok (para acesso externo ao balanceador)Bibliotecas Python listadas em requirements.txtDependências adicionaisAs bibliotecas externas necessárias são:psycopg2 — conexão com PostgreSQLpython-dotenv — leitura do arquivo .envrequests — chamadas HTTP no clienteEssas dependências podem ser instaladas com:Windows (PowerShell):python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Linux / macOS:python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
Configuração do ambienteCrie o arquivo .env na raiz do projeto a partir do exemplo:# Windows
copy .env.example .env
# Linux / macOS
cp .env.example .env
Preencha a senha do banco no arquivo .env:DB_PASSWORD=sua_senha
Suba o banco PostgreSQL (com o Docker Desktop rodando em segundo plano):docker compose up -d
Na primeira inicialização, o Docker executa automaticamente scripts/criar_banco.sql, criando as tabelas e inserindo as 48 perguntas do quiz (12 por nível).Caso ocorra conflito na porta 5432 com um PostgreSQL já instalado localmente no Windows, pare o serviço local e recrie o container:# Retirando o BD local para o pipeline utilizar o Docker corretamente:
win + r
services.msc
OK
postgresql-x64-... (botão direito -> Parar)

# Depois, no terminal do projeto:
docker compose down -v
docker compose up -d
Como executarNão há etapa de compilação, pois o projeto é escrito em Python e executado diretamente.1) Iniciar os servidores da aplicaçãoEm três terminais separados (com o ambiente virtual ativado), execute:python server.py -p 8001
python server.py -p 8002
python server.py -p 8003
2) Instalar e autenticar o NgrokInstale o agente Ngrok na máquina que executará o balanceador e confira se o comando ngrok está disponível no terminal:ngrok version
Configure o token da sua conta uma única vez. Obtenha-o no painel oficial do Ngrok e execute:ngrok config add-authtoken SEU_TOKEN
3) Iniciar o balanceador e o túnel públicoCom o PostgreSQL e os três servidores em execução, inicie o balanceador em outro terminal:python balanceador.py
Por padrão, o balanceador inicia o agente Ngrok instalado localmente e abre um único túnel HTTP para 127.0.0.1:8000. Aguarde até que ele exiba a URL pública HTTPS e mantenha esse terminal aberto. Se o comando não estiver no PATH, informe o caminho do executável:python balanceador.py --ngrok-bin "C:\caminho\para\ngrok.exe"
O cliente externo acessa apenas o balanceador pela URL pública. O balanceador distribui as requisições entre 127.0.0.1:8001, 127.0.0.1:8002 e 127.0.0.1:8003 utilizando Round-Robin e registra cada requisição em balanceador.log. Não são abertos túneis Ngrok para cada servidor ou para o PostgreSQL.4) Executar o clientePara jogar a partir de outro computador (ou via túnel público), informe a URL exibida pelo balanceador na variável QUIZ_SERVICE_URL — seja no arquivo .env (QUIZ_SERVICE_URL=https://URL-PUBLICA-EXIBIDA-PELO-NGROK) ou diretamente no terminal:Windows (PowerShell):$env:QUIZ_SERVICE_URL = "https://URL-PUBLICA-EXIBIDA-PELO-NGROK"
python client.py
Linux / macOS:export QUIZ_SERVICE_URL="https://URL-PUBLICA-EXIBIDA-PELO-NGROK"
python client.py
Para execução apenas local, inicie o balanceador sem túnel Ngrok e rode o cliente normalmente:python balanceador.py --sem-ngrok
python client.py
O cliente acessa http://127.0.0.1:8000 por padrão. Para encerrar, use Ctrl+C no terminal do balanceador (isso também encerra o agente Ngrok iniciado por ele), pare os três servidores e, se desejar parar o PostgreSQL, execute docker compose down.Estrutura principal do projetoserver.py — servidor REST da aplicaçãoclient.py — cliente interativo do jogobalanceador.py — balanceador HTTP Round-Robin com integração ao Ngrok e geração de logdocker-compose.yml — configuração do container PostgreSQLscripts/criar_banco.sql — criação das tabelas e inserção automática das 48 perguntasrequirements.txt — dependências do projeto.env.example — modelo de variáveis de ambienteObservaçõesO projeto pode ser executado sem etapa de compilação.O banco PostgreSQL deve estar em execução antes do uso do sistema.O cliente lê QUIZ_SERVICE_URL do ambiente ou do arquivo .env; caso não esteja definida ou esteja vazia, assume http://127.0.0.1:8000.