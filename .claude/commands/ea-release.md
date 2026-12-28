---
description: Corta uma versão — bump do manifest.json, commit, tag, push e release no GitHub. Uso /ea-release <x.y.z>
---

Carregue a skill **`ea-release`** e siga-a. `$ARGUMENTS` = versão SemVer alvo (ex.: `0.2.0`).

Sem argumento: mostre a versão atual (`manifest.json` → `version`), a última tag
(`git describe --tags --abbrev=0`) e o que mudou desde ela (`git log --oneline`), e proponha o
próximo número — **sem** commitar.

Regras:
- a versão mora em **três arquivos** que andam juntos: `manifest.json` (`version`), `const.py`
  (`VERSION`, usado no `?v=` do `module_url`) e `pyproject.toml` (`[project].version`), mais a
  tag; `tests/test_const.py` falha se os três arquivos divergirem;
- tag `vX.Y.Z`, push com `--tags`;
- depois da CI verde, `gh release create vX.Y.Z --verify-tag --latest`: sem release o HACS não oferece a versão;
- a versão **fica disponível** no HACS, mas não se instala sozinha: baixar + reiniciar é `/ea-deploy`.
