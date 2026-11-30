# 🎉 Aniversariantes Casa Contente

Automação que, **todo dia 1º de cada mês às 08:00 (horário de Brasília)**, busca na **Sankhya** os colaboradores **ativos** que fazem aniversário no mês, gera um **PDF festivo pronto para impressão** e envia por e-mail para o RH (destinatários definidos em `EMAIL_DESTINATARIOS`).

Roda como **Web Service no [Render](https://render.com)** (imagem Docker) com agendador interno, mural público e área do RH.

<p align="center">
  <img src="docs/pdf-exemplo-fantasia.png" width="420" alt="Exemplo do PDF gerado">
</p>

> As imagens deste README usam **dados fictícios**.

---

## Sumário
- [Como funciona](#como-funciona)
- [O PDF](#o-pdf)
- [O e-mail](#o-e-mail)
- [Mural web e área do RH](#mural-web-e-área-do-rh)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Configuração (variáveis de ambiente)](#configuração-variáveis-de-ambiente)
- [Rodando localmente](#rodando-localmente)
- [Testando o envio real para o seu e-mail](#testando-o-envio-real-para-o-seu-e-mail)
- [Deploy no Render](#deploy-no-render)
- [Configurando o Amazon SES](#configurando-o-amazon-ses)
- [Fotos dos colaboradores](#fotos-dos-colaboradores)
- [Regras de negócio](#regras-de-negócio)
- [Segurança](#segurança)
- [Solução de problemas](#solução-de-problemas)

---

## Como funciona

```mermaid
flowchart LR
    A[⏰ Agendador interno<br/>dia 1º · 08:00 BRT] --> B[🔐 Login OAuth 2.0<br/>api.sankhya.com.br/authenticate]
    B --> C[👥 GET /v1/pessoal/<br/>funcionarios-detalhados]
    C --> D{Ativo e faz<br/>aniversário no mês?}
    D -- sim --> E[📷 Busca foto<br/>opcional]
    E --> F[🎨 Gera PDF A4<br/>HTML + WeasyPrint]
    F --> G[✉️ Envia e-mail<br/>Amazon SES com anexo]
    G --> H[RH imprime 🎂]
```

1. **Autenticação na Sankhya**: usa o fluxo **oficial e mais recente**, o OAuth 2.0 *Client Credentials* com o header `X-Token`. O login antigo com `appkey` + usuário/senha foi descontinuado pela Sankhya. O token dura cerca de 5 minutos e o cliente o renova sozinho.
   ```http
   POST https://api.sankhya.com.br/authenticate
   X-Token: <token do Gateway>
   Content-Type: application/x-www-form-urlencoded

   client_id=...&client_secret=...&grant_type=client_credentials
   ```
2. **Consulta de funcionários**: usa `GET /v1/pessoal/funcionarios-detalhados`, percorrendo todas as páginas. Se o endpoint não existir no ambiente (módulo Pessoal anterior à 5.126, que é o caso hoje), o script lista os códigos em `GET /v1/pessoal/funcionarios`, filtra os ativos e busca o detalhe de cada um em `GET /v1/pessoal/funcionarios/{codigo}/empresa/{empresa}`, 5 em paralelo. Com cerca de 108 ativos, leva uns 15 segundos.
3. **Filtro**: mantém só os colaboradores **ativos** com nascimento no mês do envio (veja [Regras de negócio](#regras-de-negócio)).
4. **Fotos** (opcional): veja [Fotos dos colaboradores](#fotos-dos-colaboradores).
5. **PDF**: um template HTML/CSS (`templates/aniversariantes.html`) é renderizado com Jinja2 e convertido em PDF pelo WeasyPrint.
6. **E-mail**: enviado pelo **Amazon SES** (API v2, `SendEmail` com conteúdo *raw*), com o PDF em anexo. Veja [Configurando o Amazon SES](#configurando-o-amazon-ses).

## O PDF

- Formato **A4 retrato**, pronto para imprimir e fixar no mural.
- Mesmo visual do mural online: **topo vermelho** com bandeirinhas penduradas numa linha, confete, logo em selo branco, título "Aniversariantes de <mês>", a contagem de pessoas e borda ondulada sobre o **fundo creme**. As páginas seguintes repetem uma faixa vermelha com as bandeirinhas. Como o PDF é estático, não há textos de interação.
- Um card por pessoa com **foto** (ou as iniciais), **nome**, **empresa** e **data (DD/MM)**, em ordem de dia.
- A empresa é o **nome fantasia** cadastrado em `TSIEMP` (ex.: "CASA CONTENTE - MATRIZ"). Se ele não estiver disponível, o card mostra a razão social sem sufixos como LTDA ou ME.
- Quando há muitos aniversariantes, a lista continua nas páginas seguintes, sem cortar nenhum card.
- No final vem a **faixa amarela** com um **QR code do mural** ("Escaneie e mande seu parabéns") ao lado da mensagem. O QR aponta para o link do mural do mês, tanto no PDF do e-mail quanto no baixado pelo painel. Se o link do mural for trocado ("Gerar novo link"), os PDFs já impressos ou enviados deixam de abrir; baixe um PDF novo. A mensagem:
  > *Parabéns e muitas felicidades!*
  > Que suas vidas sejam sempre repletas de saúde, recheadas de paz, cobertas de amor e realizações maravilhosas.
- Cores da marca: vermelho `#d71921` e amarelo "sorriso" `#fdb917`, com textos em grafite `#3c3c3a`.
- As fontes da marca ([Fredoka](https://fonts.google.com/specimen/Fredoka) nos títulos e [Manrope](https://fonts.google.com/specimen/Manrope) no texto, licença OFL) e o logo (`templates/logo.svg`) ficam dentro do projeto, então o resultado é o mesmo em qualquer máquina.

## O e-mail

<p align="center">
  <img src="docs/email-exemplo.png" width="620" alt="Exemplo do e-mail enviado">
</p>

O mês e o ano mudam automaticamente para o mês do envio.

## Mural web e área do RH

Um único **Web Service** no Render (mesma imagem Docker) faz tudo:

- **`/m/<token>`: mural público.** Quem tem o link vê os aniversariantes do mês (primeiro e último nome, dia/mês e foto, sem loja, cargo, setor ou ano de nascimento) e manda parabéns com **botões de emoji** (🎉🥳🎂🎈🎁👏❤️🥂): cada clique soma um emoji que vai enchendo o card. Não há texto livre, então não há o que moderar. O link é secreto e fixo por mês. Tocando na própria foto, a pessoa abre o **gerador de card de parabéns**: uma imagem 1080×1350 (feed) ou 1080×1920 (story) com a foto, o nome, a data e os emojis que ela recebeu, pronta para **compartilhar** (menu nativo do celular) ou **baixar**. O card é desenhado no próprio navegador, então nada é enviado ao servidor.
- **`/rh`: área do RH**, com senha única (`ADMIN_SENHA`). O gestor escolhe o mês, **baixa o PDF**, **copia o link do mural**, **gera um novo link** (o antigo deixa de funcionar), usa "Atualizar da Sankhya" para recarregar o mês e tem os botões de e-mail: **Enviar teste** (só para o endereço digitado, com "[Teste]" no assunto) e **Enviar agora para o RH** (para `EMAIL_DESTINATARIOS`; marca o mês como enviado, então o envio automático do dia 1º não repete). Os dois usam os dados já carregados, sem consultar a Sankhya. No fim do painel há **Senha de acesso** para trocar a senha (pede a atual, mínimo de 8 caracteres): a nova fica no banco, só como hash, e passa a valer no lugar da variável `ADMIN_SENHA`, que serve apenas de senha inicial. Ao trocar, as outras sessões abertas saem. **Esqueceu a senha?** No Shell do Render, apague a senha trocada para voltar a valer a `ADMIN_SENHA`: `python -c "import sqlite3; c=sqlite3.connect('/data/dados.db'); c.execute(\"DELETE FROM config WHERE chave IN ('senha_hash','senha_versao')\"); c.commit()"`.
- **Envio mensal:** um agendador interno envia o e-mail com o PDF (e o link do mural, se `PUBLIC_URL` estiver definida) **no dia 1º, a partir das 08:00 de Brasília** (`HORA_ENVIO`). Se o serviço estiver fora do ar nesse horário, envia assim que voltar, no mesmo dia. A tabela `envios` evita envio duplicado. Não há mais Cron Job separado.

Os dados ficam em **SQLite** no disco persistente do Render (`/data`, 1 GB). Por isso o serviço usa o plano **starter** (sempre ligado, pois um serviço que dorme não envia o e-mail) e deve ter **uma instância só**.

Configuração: defina no serviço `ADMIN_SENHA` e `PUBLIC_URL` (o endereço `https://….onrender.com`), além das variáveis de Sankhya e SES já existentes. `SESSION_SECRET` é gerado pelo Render.

Teste local: `AGENDADOR=false DATABASE_URL=sqlite:///dados.db ADMIN_SENHA=x SESSION_SECRET=y COOKIE_SEGURO=false .venv/bin/uvicorn aniversariantes.web.app:app` e abra `http://localhost:8000/rh`. A CLI (`./run.sh --exemplo --sem-email`, `--para`) continua funcionando.

## Estrutura do projeto

```
aniversariantes-contente/
├── aniversariantes/
│   ├── __main__.py       # orquestra tudo (CLI)
│   ├── sankhya.py        # cliente da API Sankhya: login, funcionários, fotos, filtros
│   ├── pdf.py            # renderiza o template e gera o PDF
│   └── email_sender.py   # envio via Amazon SES com anexo
├── templates/
│   ├── aniversariantes.html  # layout do PDF (HTML + CSS)
│   ├── logo.svg              # logo Casa Contente
│   └── fonts/                # Fredoka + Manrope (fontes da marca)
├── fotos/                # fotos manuais opcionais (ignoradas pelo git)
├── docs/                 # imagens do README
├── Dockerfile            # imagem usada no Render
├── render.yaml           # definição do Web Service (Blueprint)
├── run.sh                # execução local
├── testar-envio.sh       # teste real enviando só para o seu e-mail
├── requirements.txt
└── .env.example          # modelo das variáveis de ambiente
```

## Configuração (variáveis de ambiente)

Localmente, copie `.env.example` para `.env`. No Render, configure as variáveis no painel (*Environment*).

| Variável | Obrigatória | Descrição |
|---|:-:|---|
| `SANKHYA_CLIENT_ID` | ✅ | Client ID da aplicação (Área do Desenvolvedor Sankhya) |
| `SANKHYA_CLIENT_SECRET` | ✅ | Client Secret da aplicação |
| `SANKHYA_X_TOKEN` | ✅ | Token da tela **Configurações Gateway** no Sankhya Om |
| `SANKHYA_BASE_URL` | | Padrão `https://api.sankhya.com.br` (sandbox: `https://api.sandbox.sankhya.com.br`) |
| `SANKHYA_CODIGO_EMPRESA` | | Filtra uma empresa. Vazio = todas |
| `SITUACOES_ATIVAS` | | Situações consideradas ativas. Padrão `1,2,3,4,5,6,7,9` |
| `MOSTRAR_FOTOS` | | `true`/`false`. Padrão `true` |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | ✅ | Chaves do usuário IAM que só pode enviar e-mail (veja abaixo) |
| `AWS_REGION` | ✅ | Região onde o SES está configurado: `us-east-2` (a mesma da loja) |
| `EMAIL_REMETENTE` | ✅ | Remetente **verificado no SES**: `Casa Contente <nao-responda@casacontente.com.br>` |
| `SES_CONFIGURATION_SET` | | Configuration set do SES, para métricas de entrega e bounce (opcional; não use o `loja`) |
| `EMAIL_DESTINATARIOS` | ✅ | E-mails do RH, separados por vírgula (ficam só no Render, fora do repositório público) |
| `NOME_EMPRESA` | | Texto do cabeçalho e do rodapé do PDF. Padrão `Casa Contente` |
| `TZ_EMPRESA` | | Fuso usado para definir "o mês atual". Padrão `America/Sao_Paulo` |

> **Sankhya:** funciona com qualquer versão do módulo Pessoal que tenha `/v1/pessoal/funcionarios`. A partir da 5.126.0, usa o `funcionarios-detalhados`, que é mais rápido. Para as fotos, a aplicação precisa de permissão no `DbExplorerSP.executeQuery`.

## Rodando localmente

```bash
# 1. Dependências de sistema do WeasyPrint
brew install pango                                         # macOS
# sudo apt install libpango-1.0-0 libpangoft2-1.0-0        # Ubuntu/Debian

# 2. Ambiente Python
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env    # preencha as credenciais

# 3. Executar
./run.sh --exemplo --sem-email    # PDF com dados fictícios (não acessa Sankhya nem envia e-mail)
./run.sh --sem-email              # PDF real do mês atual, sem enviar
./run.sh --mes 12 --sem-email     # PDF real de dezembro
./run.sh                          # gera e ENVIA para o RH (o mesmo que o Render faz)
```

O PDF fica em `saida/aniversariantes-AAAA-MM.pdf`.

Com Docker, o ambiente fica idêntico ao do Render:
```bash
docker build -t aniversariantes .
docker run --rm --env-file .env aniversariantes python -m aniversariantes --sem-email
```

## Testando o envio real para o seu e-mail

Use `testar-envio.sh` para receber o **arquivo real** (dados da Sankhya) **somente no seu e-mail**. O RH não recebe nada.

```bash
./testar-envio.sh voce@suaempresa.com.br                # mês atual
./testar-envio.sh voce@suaempresa.com.br --mes 12       # outro mês
./testar-envio.sh voce@suaempresa.com.br --exemplo      # dados fictícios (testa só o envio pelo SES)
```

O script equivale a `./run.sh --para voce@suaempresa.com.br`. A opção `--para` pode ser repetida para mandar a mais de um endereço.

**Teste no Render**: abra o Web Service → **Shell** (ou use `render ssh`) e rode, dentro de `/app`:
```bash
python -m aniversariantes --para voce@suaempresa.com.br             # dados reais, só para você
python -m aniversariantes --mes 12 --para voce@suaempresa.com.br    # outro mês
python -m aniversariantes --para voce@suaempresa.com.br --exemplo   # dados fictícios, testa só o SES
python -m aniversariantes --sem-email                               # só gera o PDF
```
> ⚠️ Sem `--para`, o comando envia para o RH de verdade.

Nos logs, um envio que deu certo mostra, nesta ordem: `Autenticado na Sankhya`, `PDF gerado: ...` e a linha final com o `MessageId` do SES.

## Deploy no Render

O serviço é um **Web Service** com runtime **Docker**, definido em [`render.yaml`](render.yaml):

| Item | Valor |
|---|---|
| Plano | **starter** (sempre ligado) com disco de 1 GB em `/data` (SQLite) |
| Comando | `uvicorn aniversariantes.web.app:app ...` (`dockerCommand` do `render.yaml`) |
| Envio mensal | agendador interno: dia 1º, a partir das 08:00 de Brasília |
| Auto-deploy | a cada push na branch `main` |

**Primeira vez:**
1. No Render, use **New → Blueprint** apontando para este repositório (lê o `render.yaml`).
2. Em **Environment**, preencha `ADMIN_SENHA`, `PUBLIC_URL`, `SANKHYA_*`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `EMAIL_REMETENTE` e `EMAIL_DESTINATARIOS`.
3. Entre em `/rh`, escolha o mês e clique em **Buscar da Sankhya** para carregar o mês atual antes do dia 1º.
4. Teste o e-mail pelo **Shell** do serviço, dentro de `/app`: `python -m aniversariantes --para voce@empresa.com.br`. (Isso grava o mês no banco, mas não marca o envio mensal como feito.)

**Para o envio mensal, confira uma vez:**
- **Environment → `EMAIL_DESTINATARIOS`** com os e-mails do RH (e não o seu, se trocou para testar);
- **Scaling** em **1 instância**;
- os logs mostram "Iniciando envio mensal" no dia 1º. Se falhar, ele tenta de novo a cada 30 min.

Se precisar reenviar o e-mail do mês, apague a linha do mês na tabela `envios` pelo Shell: `python -c "import sqlite3; c=sqlite3.connect('/data/dados.db'); c.execute('DELETE FROM envios WHERE ano=2026 AND mes=12'); c.commit()"` (ajuste o mês). Para conferir o mês seguinte com antecedência, rode `python -m aniversariantes --mes <N> --sem-email`.

## Configurando o Amazon SES

O envio usa o **mesmo Amazon SES da loja virtual** (projeto `loja-casacontente`, `docs/EMAILS-SES.md`), que já está pronto na região **`us-east-2`**:

- identidade do domínio `casacontente.com.br` verificada, com **Easy DKIM** e MAIL FROM `envio.casacontente.com.br` (DNS na Cloudflare);
- conta **fora do sandbox** (acesso de produção aprovado): entrega para qualquer endereço, inclusive os do RH;
- remetente `Casa Contente <nao-responda@casacontente.com.br>`.

### Credencial deste projeto (já criada em 03/11/2026)

O projeto tem um **usuário IAM próprio**, `aniversariantes-email`, sem acesso ao console e com uma única política *inline*, `enviar-email-aniversariantes`:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["ses:SendEmail", "ses:SendRawEmail"],
    "Resource": "arn:aws:ses:us-east-2:<ID_DA_CONTA>:identity/casacontente.com.br",
    "Condition": { "StringEquals": { "ses:FromAddress": "nao-responda@casacontente.com.br" } }
  }]
}
```

- **As duas ações são necessárias.** O envio com anexo usa o `SendEmail` da API v2 com conteúdo *raw*, que o SES autoriza como **`ses:SendRawEmail`**. Só com `ses:SendEmail`, o envio dá `AccessDeniedException`.
- A chave desse usuário fica só no `.env` local e no Render. **Não use a chave do `sync-midia`** da loja.
- Se usar um configuration set próprio (`SES_CONFIGURATION_SET`), inclua o ARN dele em `Resource`. **Não use o `loja`**: os avisos de bounce/reclamação dele vão para o backend da loja.

### Como recriar ou trocar a chave (console da AWS)

Tudo no **IAM** (https://console.aws.amazon.com/iam/), que é global: a região do topo da tela não importa.

1. **Usuário** (se não existir): **Users → Create user** → *User name* `aniversariantes-email`, sem marcar *Provide user access to the AWS Management Console* → **Next** → **Next** (sem permissões) → **Create user**.
2. **Permissão**: no usuário, aba **Permissions → Add permissions → Create inline policy** → **JSON** → cole a política acima (com o ID da conta) → **Next** → *Policy name* `enviar-email-aniversariantes` → **Create policy**.
3. **Chave**: aba **Security credentials → Access keys → Create access key** → *Application running outside AWS* (ou *Other*) → **Next** → descrição `Render - aniversariantes` → **Create access key** → **Download .csv file** (o *secret* só aparece nessa tela) → **Done**.
4. Atualize `AWS_ACCESS_KEY_ID` e `AWS_SECRET_ACCESS_KEY` no Render e no `.env` local, teste com `--para` e, se for uma troca, **desative e apague a chave antiga** (*Access keys → Actions → Deactivate*, depois *Delete*).

O limite do SES é de 40 MB por mensagem; o PDF costuma ter menos de 1 MB.

## Fotos dos colaboradores

A API REST de Pessoal da Sankhya **não retorna foto**. O sistema tenta, nesta ordem:

1. **Arquivo local** `fotos/{CODEMP}_{CODFUNC}.jpg` (ou `.png`).
2. **Sankhya**: a coluna `TFPFUN.IMAGEM`, a foto do cadastro do funcionário. A busca usa o serviço `DbExplorerSP.executeQuery` do Gateway, em lotes de até 10 pessoas por consulta. Como o `loadRecords` devolve esse BLOB vazio, o próprio SQL Server converte a imagem para base64. Só leitura; a aplicação precisa de permissão no DbExplorer.
3. **Iniciais do nome** num círculo colorido (fallback).

Uma foto que não carregar **nunca impede o envio**.

> ⚠️ **Este repositório é público.** Fotos de colaboradores são dados pessoais (LGPD). Por isso a pasta `fotos/` está no `.gitignore` e **não deve ser commitada**. Prefira manter as fotos no cadastro da Sankhya (opção 2).

## Regras de negócio

**Quem é "ativo"**: o colaborador entra no PDF quando `dadosContratuais.situacao` está em `SITUACOES_ATIVAS` **e** não tem `afastamento.dataDesligamento`.

| Código | Situação na Sankhya | Entra no PDF? |
|:-:|---|:-:|
| 0 | Demitido | ❌ |
| 1 | Atividade normal | ✅ |
| 2–7 | Afastamentos (sem remuneração, acidente, serviço militar, licença-maternidade, doença > 15 dias, outros) | ✅ |
| 8 | Transferido | ❌ |
| 9 | Aposentadoria por invalidez | ✅ |

Para listar **apenas** quem está trabalhando normalmente, use `SITUACOES_ATIVAS=1`.

Outras regras:
- Usa o **nome social** quando ele estiver preenchido.
- Ordena por dia do aniversário e depois por nome.
- Um colaborador que aparece repetido (mesma empresa + código) entra só uma vez.
- O "mês do envio" é o mês atual no fuso `America/Sao_Paulo`. O envio roda no dia 1º, a partir das 08:00 de Brasília, então sempre pega o mês que começa.
- Nada fica guardado entre execuções: a lista vem da Sankhya no momento do envio, com admissões, desligamentos e correções do mês já refletidos.

## Segurança

- **Nenhuma credencial fica no código.** Tudo vem de variáveis de ambiente. O `.env` está no `.gitignore` e no `.dockerignore`.
- No Render, as variáveis sensíveis (incluindo os e-mails do RH) são cadastradas no painel e não ficam no `render.yaml`.
- A Sankhya e o SES são acessados apenas via HTTPS.
- O usuário IAM do SES (`aniversariantes-email`) é **exclusivo deste projeto** e tem **permissão mínima**: só envia e-mail, só pelo domínio `casacontente.com.br`, só como `nao-responda@` e só na região `us-east-2`.
- Os PDFs gerados (`saida/`) e as fotos (`fotos/`) **não são versionados**.
- Mensagens de erro não exibem tokens nem senhas.
- Para trocar credenciais, gere um novo *client secret* na Área do Desenvolvedor Sankhya ou um novo X-Token no Sankhya Om e atualize as variáveis no Render.

## Solução de problemas

| Sintoma | Causa provável |
|---|---|
| `Falha na autenticação Sankhya (401)` | `client_id`, `client_secret` ou `X-Token` inválidos ou expirados |
| PDF sem fotos (só iniciais) | Foto não cadastrada em TFPFUN, ou a aplicação não tem permissão no `DbExplorerSP`. O log mostra um aviso com o motivo |
| `MessageRejected: Email address is not verified` | Remetente não verificado no SES; ou a conta ainda está no **sandbox** e o destinatário também não está verificado |
| `AccessDeniedException` com `sa-east-1` (ou outra região) na mensagem | `AWS_REGION` errada: precisa ser `us-east-2` |
| `AccessDeniedException` ... `not authorized to perform 'ses:SendRawEmail'` | Falta `ses:SendRawEmail` na política do usuário IAM |
| `AccessDeniedException` com `user/sync-midia` na mensagem | Está usando a chave da loja; troque pela do `aniversariantes-email` |
| `AccessDeniedException` (outros casos) | Remetente diferente de `nao-responda@casacontente.com.br`, ou a política não cobre a identidade `casacontente.com.br` |
| `InvalidClientTokenId` / `SignatureDoesNotMatch` | Chave AWS copiada errada (espaço sobrando, caractere faltando) ou desativada |
| `NoCredentialsError` | `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` não configuradas |
| `cannot load library 'libgobject-2.0-0'` (macOS) | Instale o Pango (`brew install pango`). O `run.sh` já ajusta o `DYLD_FALLBACK_LIBRARY_PATH` |
| E-mail não chegou | Confira a aba **Logs** no Render (procure o `MessageId`) e a caixa de spam |
| E-mail do dia 1º não saiu | Veja os logs do serviço ("Falha no envio mensal"); ele tenta de novo a cada 30 min no próprio dia 1º. Confira se o serviço não está suspenso |
| E-mail do mês foi só para uma pessoa | Sobrou `--para` em **Settings → Docker Command** ou `EMAIL_DESTINATARIOS` ficou com o e-mail de teste |

---

Documentação oficial da Sankhya: [Autenticação OAuth 2.0](https://developer.sankhya.com.br/reference/post_authenticate) · [Funcionários detalhados](https://developer.sankhya.com.br/reference/get_v1-pessoal-funcionarios-detalhados) · [Requisições via Gateway](https://developer.sankhya.com.br/reference/requisições-via-gateway)
