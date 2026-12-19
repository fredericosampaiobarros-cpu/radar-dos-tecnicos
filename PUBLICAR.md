# Como publicar a versão 4 (passo a passo, sem programar)

Tempo estimado: 10 minutos. Tudo pelo site do GitHub.

## 1. Enviar os arquivos

1. Descompacte `radar-dos-tecnicos-v4.zip` no seu computador. Abra a pasta `radar-dos-tecnicos-v4`.
2. Abra https://github.com/fredericosampaiobarros-cpu/radar-dos-tecnicos
3. Clique em **Add file → Upload files**.
4. Arraste para a janela **todo o conteúdo da pasta** (não a pasta em si):
   `index.html`, `README.md`, `PUBLICAR.md`, e as pastas `data`, `pipeline`, `relatorios`, `site`.
   O GitHub mantém a estrutura de pastas.
5. Em "Commit changes", escreva `Versão 4` e clique em **Commit changes**.

Em 1–2 minutos o site já mostra a versão 4 (o `index.html` novo substitui o antigo).

## 2. Criar a atualização automática

A pasta `.github` começa com ponto e costuma ficar escondida no Mac/Windows, por isso ela é criada à mão:

1. No repositório, clique em **Add file → Create new file**.
2. No nome do arquivo, digite exatamente: `.github/workflows/atualizar.yml`
3. Abra o arquivo `atualizar.yml` que está em `radar-dos-tecnicos-v4/.github/workflows/` (no Mac: Finder, pressione Cmd+Shift+. para mostrar pastas ocultas; no Windows: Exibir → Itens ocultos), copie todo o conteúdo e cole no GitHub.
4. Clique em **Commit changes**.

## 3. Dar permissão de gravação à atualização

1. **Settings → Actions → General**.
2. Em **Workflow permissions**, marque **Read and write permissions** e salve.

A secret `API_FOOTBALL_KEY` que você já criou continua valendo; nada muda nela.

## 4. Rodar pela primeira vez e conferir

1. Aba **Actions → Atualizar Radar dos Técnicos → Run workflow**.
2. Quando terminar (bolinha verde), clique na execução e leia o **resumo**:
   - **Coleta CBF**: se aparecer `CANCELADO`, o teste de segurança com súmulas já conhecidas
     não bateu. Nada é alterado e o site segue com a base atual. Me envie esse resumo para
     ajustar o leitor de súmulas.
   - **Técnicos da API**: deve mostrar quantos jogos de Libertadores, Sul-Americana e estaduais
     ganharam técnico. Com o plano gratuito isso completa em 1 a 3 dias.
3. Depois disso, roda sozinho todo dia às 7h (Brasília). Se uma verificação falhar,
   nada é publicado e o GitHub manda um e-mail.

## O que não precisa fazer

- Não edite o `index.html` à mão: ele é recriado a cada atualização a partir de `site/template.html` e dos dados.
- O workflow antigo `auditar-cobertura.yml` pode ficar; ele só roda quando acionado manualmente.
- O arquivo `codigo-radar.txt` é da versão antiga restrita à Série A e não é usado. Pode apagar quando quiser.
