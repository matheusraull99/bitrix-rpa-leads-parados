# Negócios parados — RPA para Bitrix24

[![CI](https://github.com/matheusraull99/bitrix-rpa-leads-parados/actions/workflows/ci.yml/badge.svg)](https://github.com/matheusraull99/bitrix-rpa-leads-parados/actions/workflows/ci.yml)
[![Relatório de terça](https://github.com/matheusraull99/bitrix-rpa-leads-parados/actions/workflows/publicacao.yml/badge.svg)](https://github.com/matheusraull99/bitrix-rpa-leads-parados/actions/workflows/publicacao.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Sem dependências](https://img.shields.io/badge/depend%C3%AAncias-nenhuma-brightgreen)

**Toda terça-feira, 09:20**, este robô varre o funil atrás de oportunidade esquecida: negócio aberto, ninguém falou com o cliente, o dinheiro parado ali. Ele prioriza, cobra o responsável no Bitrix e publica o resumo como **issue aberta** — [veja os relatórios](../../issues?q=is%3Aissue+label%3Arelatorio) e comente.

## O problema

Todo CRM acumula negócio que ninguém fechou nem descartou. Fica no funil inflando o forecast, e ninguém percebe porque não existe uma tela que diga "esse aqui você abandonou há 40 dias".

O relatório sai assim:

```
18 negocios abertos sem contato ha 5 dias ou mais,
somando R$ 244.600,00 em pipeline esquecido.

> 11 em nivel critico, R$ 148.100,00 em risco. Esses vao primeiro.

| Nivel   | Negocio                                  | Valor        | Parado ha | Responsavel   |
|---------|------------------------------------------|--------------|-----------|---------------|
| Critico | Pacote de treinamento - Oficina Progresso| R$ 17.300,00 | 56 dias   | Elisa Marques |
| Critico | Pacote de treinamento - Estudio Lumen    | R$ 39.800,00 | 24 dias   | Diego Sampaio |
| Atencao | Upgrade de plano - Cafe Serra Verde      | R$ 33.000,00 | 9 dias    | Bruno Tavares |
```

## As três decisões que dão o resultado

**1. "Parado" não é só `DATE_MODIFY`.** Uma ligação registrada é sinal de vida, e no Bitrix ela mora em `crm.activity`, não no negócio. O robô considera a data mais recente entre atividade registrada, `LAST_ACTIVITY_TIME` e `DATE_MODIFY` — senão cobraria gente que acabou de falar com o cliente.

**2. Criticidade cruza dinheiro com tempo.** R$ 50 mil parados há 3 dias e R$ 3 mil parados há 50 dias são problemas diferentes:

| | Valor alto (≥ R$ 10 mil) | Valor comum |
|---|---|---|
| **≥ 3× o limite** | Crítico | Crítico (abandonado) |
| **≥ 2× o limite** | Crítico | Atenção |
| **≥ 1× o limite** | Atenção | Monitorar |

**3. Teto de tarefas por pessoa.** Quinze tarefas para o mesmo vendedor numa terça de manhã não é cobrança, é ruído — e ruído treina o time a ignorar o robô. O padrão é 3 por execução; o resto entra na próxima rodada por ordem de criticidade, e o relatório diz exatamente o que ficou de fora.

## Rodando em 30 segundos

```bash
git clone https://github.com/matheusraull99/bitrix-rpa-leads-parados.git
cd bitrix-rpa-leads-parados
python -m rpa_leads_parados --modo mock
```

Sem `pip install`, sem `.env`, sem conta no Bitrix. Os dados de exemplo usam datas relativas, então a demonstração nunca fica desatualizada.

## Ligando no seu Bitrix24

1. **Aplicativos → Desenvolvedores → Webhook de entrada**, com permissão de `crm`, `task` e `user`.
2. `cp .env.example .env` e preencha `BITRIX_WEBHOOK`.

```bash
python -m rpa_leads_parados --modo real              # só lê e relata
python -m rpa_leads_parados --modo real --aplicar    # cria as tarefas
```

**Sem `--aplicar` nada é escrito no CRM.** Um robô de leitura que vira robô de escrita sem aviso é a forma mais rápida de perder a confiança do time comercial — então a escrita é opt-in, e `--aplicar` sem `--modo real` é recusado na entrada.

### Opções

```
--modo {mock,real}          padrão: mock
--dias N                    dias sem contato para considerar parado (padrão: 5)
--valor-alto N              a partir daqui sobe de criticidade (padrão: 10000)
--max-por-responsavel N     teto de tarefas por pessoa; 0 remove (padrão: 3)
--aplicar                   cria as tarefas de verdade
--saida CAMINHO             pasta dos arquivos (padrão: ./saida)
```

Defina `BITRIX_PORTAL=https://suaempresa.bitrix24.com.br` para que a tarefa criada traga o link direto do negócio.

## Como está construído

```
rpa_leads_parados/
├── bitrix.py      cliente REST (só biblioteca padrão) + cliente mock
├── coleta.py      negócios abertos, mapa de atividades, nomes
├── regras.py      funções puras: parado, criticidade, priorização
├── acoes.py       criação de tarefa — o único lugar que escreve no CRM
├── relatorio.py   montagem do Markdown
├── config.py      leitura de .env sem dependência externa
└── saida.py       Markdown, CSV e JSON
```

Escrita isolada em um módulo só é o que torna o `--aplicar` auditável: dá para ler `acoes.py` inteiro em dois minutos e saber tudo que o robô é capaz de fazer no seu CRM. A falha de uma tarefa é capturada por item — as outras dezenove continuam.

## Testes

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

24 testes cobrindo a matriz de criticidade, o teto por responsável, o caso "atividade recente salva o negócio" e o contrato de escrita (o modo simulação **não** pode encostar no CRM — isso é testado).

## Um por dia útil

Este é o robô de **terça-feira**, parte de uma série de cinco automações para Bitrix24:

| Dia | Robô | O que resolve |
|---|---|---|
| Segunda | [Pulso semanal](https://github.com/matheusraull99/bitrix-rpa-pulso-semanal) | Fecha a semana do funil |
| **Terça** | **Negócios parados** (este) | Acha oportunidade esquecida e cobra o responsável |
| Quarta | [Higienização do CRM](https://github.com/matheusraull99/bitrix-rpa-higienizacao-crm) | Audita CPF/CNPJ, telefone, e-mail e duplicados |
| Quinta | [SLA de tarefas](https://github.com/matheusraull99/bitrix-rpa-sla-tarefas) | Mede prazo em dias úteis e escala o atraso |
| Sexta | [Backup do CRM](https://github.com/matheusraull99/bitrix-rpa-backup-semanal) | Exporta tudo com manifesto e verificação de integridade |

## Contribuindo

A matriz de criticidade e o teto de 3 tarefas são chutes informados, não verdade revelada. Se no seu time o número certo é outro, **abra uma issue contando** — é o tipo de discussão que melhora o projeto.

## Licença

MIT — veja [LICENSE](LICENSE).
