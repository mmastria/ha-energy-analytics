---
description: Corta uma versão — bump do manifest.json, commit, tag e push. Uso /ea-release <x.y.z>
---

Carregue a skill **`ea-release`** e siga-a. `$ARGUMENTS` = versão SemVer alvo (ex.: `0.2.0`).

Sem argumento: mostre a versão atual (`manifest.json` → `version`), a última tag
(`git describe --tags --abbrev=0`) e o que mudou desde ela (`git log --oneline`), e proponha o
próximo número — **sem** commitar.

Regras:
- a versão mora em **dois** lugares que andam juntos: `manifest.json` (`version`) **e** `const.py`
  (`VERSION`, usado no `?v=` do `module_url`); `tests/test_const.py` falha se divergirem;
- tag `vX.Y.Z`, push com `--tags`;
- a tag **fica disponível** no HACS, mas não se instala sozinha: baixar + reiniciar é `/ea-deploy`.
