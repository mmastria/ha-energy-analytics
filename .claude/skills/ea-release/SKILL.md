---
name: ea-release
description: Cortar uma versão da integração — bump do version no manifest.json, commit, tag, push e release no GitHub. Use quando o usuário pedir release/tag/versão nova. A release publicada é o que o HACS passa a oferecer como versão instalável.
---

# Release

## Onde a versão mora

**Em três arquivos, sempre juntos (mais a tag):**

1. `custom_components/energy_analytics/manifest.json` → `"version"` — o HACS exige esse campo em
   integração e oferece a **última release** do repositório como versão a baixar;
2. `custom_components/energy_analytics/const.py` → `VERSION` — vira o `?v=` do `module_url`
   (cache-busting do `panel.js` e dos irmãos);
3. `pyproject.toml` → `[project].version`;
4. a **tag** `vX.Y.Z` **e a release publicada nela** — é a release que o HACS oferece como versão instalável.

`tests/test_const.py` (`test_version_igual_ao_manifest` e `test_pyproject_na_mesma_versao`) falha se
os **três arquivos** divergirem — rode a suíte antes de commitar. A tag não é testada: confira a
mão. Não há versão no `hacs.json`.

`hacs.json` guarda `"homeassistant": "2026.7.0"` = **versão mínima do HA**. Só mexer nele quando
uma API nova exigir piso maior.

## Passos

1. Bump em `manifest.json`, em `const.VERSION` **e** em `pyproject.toml` (SemVer).
2. Checagem estática (a mesma da skill `ea-deploy`, passo 1) + `uv run python -m unittest discover -s tests`.
3. Commit + tag + push:
   ```bash
   git add -A
   git commit -m "chore: release v0.2.0"
   git tag v0.2.0
   git push origin main --tags
   ```
   Se o remoto estiver à frente: `git pull --rebase origin main` antes.
4. Esperar a CI passar (`hacs/action` + `hassfest`) — ela roda no push. Nada rodou? Veja
   `gh workflow list --all`: o GitHub desativa o `Validate` por inatividade. Reative e dispare à mão:
   ```bash
   gh workflow enable Validate
   gh workflow run Validate --ref main
   ```
5. **Publicar a release** (sem ela o HACS segue oferecendo a anterior):
   ```bash
   gh release create v0.2.0 --verify-tag --latest --title v0.2.0 --notes "o que mudou"
   ```
6. Instalar no HA (`/ea-deploy` a partir do passo 3): a versão **fica disponível**, mas o HACS não
   baixa nem reinicia sozinho.

## Como o HACS resolve a versão

Remoto: **`github.com/mmastria/ha-energy-analytics`** (público — o HACS exige público, e resolve
só `owner/repo` do github.com). Adicionado como **repositório custom**, id `1319738301`.

**O HACS resolve pela última _release_ do GitHub, não pela tag.** Da v0.4.0 à v0.12.8 só houve tags e o
`available_version` ficou parado em `v0.4.0`. Ele baixa de
`https://github.com/{repo}/archive/{version}.zip`, então uma tag sem release ainda se instala, mas só
passando a versão. Sem nenhuma release, ele acompanharia o branch default pelo SHA do commit.
**Tag + release são mecanismo de entrega, não organização.**

Fixar uma versão na instalação:
`ha_manage_hacs(action="download", repository_id="mmastria/ha-energy-analytics", version="v0.2.0")`.

⚠️ Owner é `mmastria`, com dois `m` — `github.com/mastria/…` é 404, e a `hacs/action` cobra URL que
existe em `documentation` e `issue_tracker`.

## CI

`.github/workflows/validate.yml` roda `hacs/action@main` (`CATEGORY: integration`) e
`home-assistant/actions/hassfest@master`, em todo push e PR. O que a `hacs/action` cobra:

- `manifest.json` com `version`, `documentation` e `issue_tracker` apontando para **URLs que
  existem**;
- `hacs.json` válido;
- estrutura `custom_components/<domain>/`.
