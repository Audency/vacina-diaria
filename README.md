# Vacina Diária

Prepara e envia por e-mail um resumo diário sobre epidemiologia de vacinas.

## Comandos

| Objetivo | Comando |
|---|---|
| Rodar os testes (sem internet) | `python3 -m unittest` |
| Ver uma prévia, sem enviar | `python3 -m vacina.principal --previa` |
| Ver a prévia de um domingo | `python3 -m vacina.principal --previa --data 2027-01-03` |
| Testar a senha do Gmail, sem enviar | `python3 -m vacina.principal --testar-gmail` |
| Enviar de verdade | `python3 -m vacina.principal` |

Custo: zero. Não é preciso instalar nada além do Python 3.9 ou mais novo.

O resumo por IA é opcional, pago e vem desligado. Para usar: Python 3.10 ou mais novo,
`pip install -r requirements.txt`, `ANTHROPIC_API_KEY` e `USAR_IA=sim` no `.env`.

## App

O app fica em `site/`. Para abrir no Mac:

    python3 -m http.server 8412 --bind 127.0.0.1 --directory site

Depois acesse http://localhost:8412/ (ou http://localhost:8412/?exemplo para ver com exemplos).
O arquivo `site/dados/edicoes.json` é atualizado após cada envio e será **público**.
Favoritos, "já li" e anotações ficam só no aparelho e não passam pelo Git.

## Senhas e chaves

Copie `.env.exemplo` para `.env` e preencha. O `.gitignore` impede que o `.env` vá para o Git.

## Onde fica cada coisa

- `vacina/pubmed.py`: busca e pontuação dos artigos
- `vacina/crossref.py`: validação de DOI e retratação
- `vacina/noticias.py`: OMS, OPAS, Ministério da Saúde e Anvisa (só título, data e link)
- `vacina/extrato.py`: trechos literais do resumo, sem IA
- `vacina/ia.py`: resumo pago, opcional; `vacina/checagem.py`: conferência dos números
- `vacina/correio.py`: montagem e envio; `vacina/historico.py`: evita repetição
- `vacina/publicacao.py`: grava a edição para o app
- `dados/`: artigos clássicos, conceitos e histórico de envios

## Limites conhecidos

- Os trechos são escolhidos por regras simples e podem não ser os mais importantes.
- Com IA ligada, a checagem pega número inexistente no texto, mas não um número certo usado no contexto errado.
- As páginas do Ministério e da Anvisa podem mudar de formato. Se isso ocorrer, o e-mail avisa.
