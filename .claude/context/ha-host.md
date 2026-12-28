# Instância alvo — casa "Arua"

Este projeto é **pessoal, para uma instância só**. Hardcodes de instância são aceitos (decisão
travada com o usuário); não há PR no `home-assistant/brands` a fazer, nem intenção de entrar na
loja default do HACS. O repo é público **só porque o HACS exige** para baixar — ver
*Não-distribuição* em `decisions.md`. Consequência: ícone cinza "icon not available" no HACS, e é
esperado.

## Acesso — MCP (API do HA e SSH ao host)

A config do app desktop do Claude traz **um** servidor para este projeto (`ha-mcp`), além do `ha-ssh`.
Desde 2026-12-17 **há acesso SSH ao host** pelo MCP **`ha-ssh`** (leitura e comandos, estes com
aprovação do usuário) — útil para ver `/media/EDP`, o `contas.json` e os logs do host. **Continua
sem existir caminho para copiar código para o servidor**: a entrega é só pelo HACS (abaixo). Não
use o SSH para editar `custom_components/` no host.

| o quê | como |
|---|---|
| host (pasta das contas, arquivos) | MCP `ha-ssh` (`/media/EDP`: `AAAA-MM.pdf|xml` + `contas.json`) |
| API core do HA | MCP `ha-mcp` (`mcp-proxy` → `http://<ip-do-ha>:9584/…`) |
| UI / painel | navegador: `http://homeassistant:8123/energy-analytics` |
| logs | `ha_get_logs(source="error_log"\|"system", search="energy_analytics")` |
| estado da entry | `ha_get_integration(query="Energy Analytics")` |
| estado no HACS | `ha_get_hacs_info(action="search", query="energy analytics")` |
| instalar/atualizar | `ha_manage_hacs(action="download", repository_id="mmastria/ha-energy-analytics")` |
| ativar o código novo | `ha_restart(confirm=True)` — **confirme com o usuário antes** |
| prefs do painel de Energia | `ha_manage_energy_prefs` |

Consequência prática: mesmo com SSH, o código da integração só é provado pelo `installed_version`
do HACS × o commit deste repo; não se compara md5 arquivo a arquivo.

## Pasta das contas e automação (Planner)

`/media/EDP` (constante `const.BILLS_DIR`) guarda as contas da EDP e o `contas.json` — conteúdo
real e pessoal, **nunca** copiado para o repo. A integração `folder_watcher` observa essa pasta, e a
automação **"EDP / Lê Contas"** (`automation.edp_le_contas`, criada e ligada) dispara em
`event.folder_watcher_media_edp` com `event_type: closed`, só para arquivos `AAAA-MM.pdf|xml` (assim o
`contas.json` não a faz entrar em loop), espera 10 s sem novos eventos e chama
`energy_analytics.ler_contas`; modo `restart`. Conferida em 2026-12-28.

## Entrega = HACS

Remoto: **`git@github.com:mmastria/ha-energy-analytics.git`** (público, github.com — é o que o
HACS exige). Adicionado ao HACS como **repositório custom**, categoria `integration`, id
`1319738301`.

O caminho de uma mudança até a casa:

```
edita aqui → checagem estática → git commit → push da branch de trabalho → merge → tag → release no GitHub
   → ha_manage_hacs(action="download", repository_id="mmastria/ha-energy-analytics")
   → ha_restart(confirm=True)        ← sem isto o Python do HA segue com o código velho
   → /ea-verify
```

**O HACS oferece a última _release_ do GitHub; tag sozinha não basta.** Da v0.4.0 à v0.12.8 só houve tags
e o `available_version` ficou em `v0.4.0`: sem aviso de atualização, e um download sem `version` podia
voltar para ela. Uma tag sem release ainda se instala passando `version="vX.Y.Z"`. Num repositório sem
nenhuma release, o HACS acompanha o branch default e a versão é o SHA do commit. O
`installed_version` atual está em `CLAUDE.md` > Estado (última conferência); não se repete aqui.

⚠️ Atenção ao owner: o remoto é **`mmastria`** (dois `m`). `github.com/mastria/ha-energy-analytics`
**não existe** (404) — `documentation` e `issue_tracker` do manifest apontando para lá reprovam na
`hacs/action`.

## Versões (conferidas 2026-12-28 por `ha_get_system_health`)

- Home Assistant Core **2026.12.3**, instalação **Supervised**, amd64, Debian 12, Supervisor
  2026.12.4.
- **Python 3.14.10** — `health_info.data.homeassistant.info.python_version`. O `.venv` local fica em
  **3.14.6** (mesma série, patch diferente aceito: ver `decisions.md`, regra 10 e `/ea-env`).
- O HACS virou o **Marketplace** do próprio HA na 2026.11 (aparece como `marketplace` no system
  health); as ferramentas do `ha-mcp` seguem com `hacs` no nome.
- Recorder = **PostgreSQL 18.6** + TimescaleDB (por isso `DISTINCT ON` e `~` são aceitáveis),
  base com ~76 GiB.

## Outras integrações custom instaladas

Nenhuma colide com o domínio `energy_analytics`: `hacs`, `spook`, `spook_inverse`, `pyscript`,
`device_tools`, `huawei_solar`, `alexa_media`, `bermuda`, `watchman`, `xtend_tuya`,
`smartthinq_sensors`, `solcast_solar`, `import_statistics`, `history_editor`, `ha_mcp_tools`,
`mcp_assist`, `unifi_wan`, `advanced_snapshot`, `astroweather`, `nhs`, `openai_whisper_cloud`.

## Git

Git local é liberado neste projeto — não há hook bloqueando escrita.

`git push` **não é opcional nem cosmético: é o deploy.** Commit local que não foi empurrado é
mudança que o HA não tem como enxergar.
