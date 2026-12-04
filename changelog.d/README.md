# Notas de versão (towncrier)

Um arquivo por mudança, uma linha:

    changelog.d/<slug>.<tipo>.md

Tipos: `feature` (novidade), `improvement` (melhoria), `bugfix` (correção), `security` (segurança e
privacidade), `removal` (remoção) e `misc` (bastidores: teste, CI, refatoração; não aparece no changelog).

O texto é para quem visita o site, não para quem lê o código: verbo no presente, o sujeito é o que a
pessoa vê ("A página de cada projeto…", "O site…"), sem nome de biblioteca, comando ou variável.
Segurança se descreve pela proteção, nunca pela brecha. O `<slug>` é interno e não aparece.

Na release, `towncrier build --version X.Y.Z` junta os fragmentos em `CHANGELOG.md` e apaga os
arquivos (ver "Release" em `docs/operations.md`). A catraca `python scripts/ci/changelog_lint.py` roda no CI e
reprova nome fora do padrão, frase com cara de commit e branch que muda código sem fragmento.
