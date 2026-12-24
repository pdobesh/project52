# Nastavení z `project50`: návrh změn společných souborů

Stav: **vlastník schválil 2026-12-24 všechno.** P1 až P4 jsou zapsané beze změny v `docs/lab-settings.md`,
`.gitleaks.toml` a `.pre-commit-config.yaml`. U P5, P6 a N1 přijal doporučení: P5 a P6 jsou také v
`docs/lab-settings.md`, místo bodu „Owner's commands“ v oddílu „Open“; N1 je v plánu Briefu 16 a zatím
nic nemění. Text níže zůstává ve znění, které vlastník schvaloval.
Podklad je `review/nastaveni-z-project50-2026-12-24.md`; čísla P1 až P6 a N1 jsou odtud. V
[plánu Briefu 16](../PLAN.md#rozhodne-vlastník) je to otázka 13.

## P1 až P4: přesné znění
Vyzkoušeno 2026-12-24 na kopii: změny `docs/lab-settings.md` se zapíší bez chyby. S navrženým
`.gitleaks.toml` nenašel gitleaks 8.30.1 v souborech repozitáře nic a na čtyřech podstrčených vzorcích
(ARN s číslem účtu, samotné číslo, číslo ve jménu bucketu, e-mail) zabrala všechna čtyři nová pravidla.
Hook `pre-commit` vyzkoušený není.

V blocích `diff` je řádek s `-` úsek, který v `docs/lab-settings.md` stojí právě jednou, a `+` jeho
náhrada. Kde `-` chybí, patří řádky s `+` hned za řádek, který obsahuje uvedený úsek.

### P1. Příkazy pro vlastníka
Nový oddíl `docs/lab-settings.md` před „Security gate“. `CLAUDE.md` má pravidlo v jedné větě, tady je
rozepsané podle `project50`.

```diff
   Apply uses the saved plan after its SHA-256 is compared.
+
+## Commands for the owner
+
+Taken over from `project50`. For every command that the owner is asked to run: in a plan, a README, a
+runbook, a hand-over and in the conversation with a session.
+
+- WSL bash. No PowerShell and no `cmd` syntax. The block is marked `bash`; a long command goes on with
+  a backslash.
+- Start at the root of the checkout: `cd /mnt/c/pokusy/project52`. Paths are `/mnt/c/...`.
+- Windows tools with `.exe`: `aws.exe`, `terraform.exe`, `gh.exe`. Tools that are installed only in WSL
+  (`gitleaks`, `pre-commit`, `tflint`, `trivy`, in `~/.local/bin`) without it.
+- A profile for one command only, never with `export`:
+
+  ```bash
+  WSLENV=AWS_PROFILE AWS_PROFILE=<profile> terraform.exe -chdir=<root> init -backend-config=backend.hcl
+  ```
+
+- Output that is saved or passed on holds no account ID, also inside an ARN or an error message.
```
```diff
 - **Day-0 probes** of `reference-ds-stack.md` have not run on the account.
+- **Owner's commands.** The names of the owner's AWS profiles and the Python interpreter are not decided;
+  until then a command says `<profile>` and `<python>`.
```

### P2. Kontrola před commitem
Dva nové soubory v kořeni, v commitu 0. Vycházejí z `project51`, který je už zúžil z `project50`.

- **Výjimky** jsou probrané znovu. Vypadly: falešný token a velikost souboru z důkazů `project50`,
  dvě další ukázková čísla účtu, testovací adresy Briefů 11, 13 a 15 a název souboru systemd. Zbyly jen
  adresy noreply a `example.com`, `git@` a `user@` v adresách klonu a jediné číslo účtu, ukázkové z
  dokumentace AWS, protože ho jmenuje `review/` a otázka N1.
- **`pre-commit install` je krok vlastníka a má háček.** Nainstalovaný hook spouští každý commit v tomhle
  checkoutu i ve worktree. Je psaný pro WSL: `git.exe` z Windows nenajde `pre-commit` a commit odmítne.
  Sessions dnes commitují z Windows, takže by jim přestaly procházet commity. `project51` má proto
  soubory v repozitáři, ale hook nainstalovaný nemá. Návrh: totéž, a gitleaks pouští brána.

```diff
   the gate has not passed.
+- `.pre-commit-config.yaml` runs gitleaks with `.gitleaks.toml` on the staged changes. Only the owner runs
+  `pre-commit install`, in WSL, and only when every session commits from WSL: under `git.exe` the hook
+  does not find `pre-commit`, and the commit is refused. Until then the gate runs gitleaks with the same
+  file.
```

Soubor `.gitleaks.toml`:

```toml
# gitleaks rules for this public repository: the default rules plus what CLAUDE.md forbids and
# the default rules do not see. Taken from project50 and project51; their exceptions are left out.
# Every value in an allowlist below is an exact documented one; widen none of them to a pattern class.
# The default rules skip a file with this name: nothing scans it, so never write a real value here.
title = "project52"

[extend]
useDefault = true

# Ignored tool folders. "gitleaks dir" does not read .gitignore, and none of these can be committed.
[[allowlists]]
description = "ignored tool folders"
paths = [
  '''(^|/)\.venv/''',
  '''(^|/)\.terraform/''',
  '''(^|/)\.pytest_cache/''',
  '''(^|/)\.ruff_cache/''',
  '''(^|/)__pycache__/''',
  '''(^|/)\.tools/''',
  '''(^|/)\.scratch/''',
]

[[rules]]
id = "aws-arn-with-account"
description = "AWS ARN that contains an account ID"
regex = '''arn:aws[a-z-]*:[a-z0-9-]+:[a-z0-9-]*:[0-9]{12}:'''
keywords = ["arn:aws"]

[[rules]]
id = "aws-account-id"
description = "12-digit number (AWS account ID)"
regex = '''(?:^|[^0-9A-Za-z_.-])([0-9]{12})(?:$|[^0-9A-Za-z_])'''
secretGroup = 1
[rules.allowlist]
# The AWS documentation example ID, named in review/ and in the open question N1. Tests use <ACCT>.
regexes = ['''^111122223333$''']

# The rule above skips a number after "-", "_" or ".", because the last group of a UUID can be 12
# digits. A bucket or role name puts the account ID in the same place, but after a word: a group with a
# letter that no hexadecimal number has.
[[rules]]
id = "aws-account-id-in-name"
description = "AWS account ID inside a name, for example <bucket>-<account ID>-<region>"
regex = '''[0-9A-Za-z]*[g-zG-Z][0-9A-Za-z]*[_.-]([0-9]{12})(?:$|[^0-9A-Za-z])'''
secretGroup = 1

[[rules]]
id = "personal-email"
description = "E-mail address other than a GitHub noreply or example address"
regex = '''[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'''
keywords = ["@"]
[rules.allowlist]
regexes = [
  '''@users\.noreply\.github\.com$''',
  '''@example\.(com|org|net)$''',
  '''^noreply@(anthropic|github)\.com$''',
  '''^git@github\.com$''',
  # Made-up user name in clone URLs that the security agent names
  '''^user@github\.com$''',
]
```

Soubor `.pre-commit-config.yaml`:

```yaml
# Local gate before a commit: no secrets, account IDs or personal e-mails in staged changes.
# Install, only the owner, in WSL bash:  pre-commit install
# Run by hand, in WSL bash:              pre-commit run --all-files   (reads staged changes only)
# The hook then runs for every commit in this checkout and its worktrees, whichever session makes it. It
# is written for WSL: git.exe on Windows does not find pre-commit and refuses the commit. Install it only
# when all sessions commit from WSL.
# The whole tree and the history are scanned by the security gate (.claude/agents/public-repo-security.md).

repos:
  - repo: https://github.com/gitleaks/gitleaks
    rev: 83d9cd684c87d95d656c1458ef04895a7f1cbd8e  # frozen: v8.30.1
    hooks:
      # Uses the gitleaks binary installed in ~/.local/bin of WSL (no Go build). It reads
      # .gitleaks.toml. Without pass_filenames: false gitleaks gets file names as arguments and
      # fails ("accepts at most 1 arg(s)").
      - id: gitleaks-system
        pass_filenames: false
```

### P3. Po sloučení pull requestu
Adresa se nikdy nevypisuje, ani v hlášení; stačí hash commitu.

```diff
-| Merge methods | rebase only |
+| Merge methods | rebase only, with `gh pr merge --rebase` on the owner's word. After every merge the session checks the author and committer e-mail of each new commit: only GitHub noreply addresses. It reports a wrong one by commit hash, never by the address |
```

### P4. Která identita je za profilem
Číslo účtu je v odpovědi toho volání, proto se nevypisuje celá.

```diff
-| Claude's identity | `claude-ro` (profile `default`, read-only): checks and `terraform plan -lock=false` |
+| Claude's identity | `claude-ro` (profile `default`, read-only): checks and `terraform plan -lock=false`. Which identity a profile has is read with `aws sts get-caller-identity`, without printing the account ID; never with `aws configure` |
```

## Co rozhoduje vlastník

### P5. Jména profilů v příkazech
`project50` má `tf-admin` pro bootstrap, `rl-apply` a `rl-operator`. V `project52` jdou stacky přes
`terraform.yml`, takže lokální profil pro apply potřeba není; zbývá bootstrap a role `rl-ds-operator`.

- **Doporučení:** `tf-admin` pro bootstrap, vlnu 1 a ruční test 2, `rl-ds-operator` pro vlnu 2 a ruční
  kroky. `.claude/settings.json` oba profily session už zakazuje.
- Profil `rl-ds-operator` si vlastník založí v `~/.aws/config` až po bootstrapu, kdy role vznikne.

### P6. Který Python v příkazech vlastníka
`project50` volá z WSL `python.exe` z `.venv` Windows. `CLAUDE.md` chce generátory a datové nástroje ve
WSL, protože s CRLF vyjdou jiné hashe.

- **Doporučení:** podle toho, co nástroj dělá. Co zapisuje hashované soubory (generátory `labsim`, holdout,
  plná mřížka), běží v Pythonu ve WSL. Co volá AWS pod profilem vlastníka (`probe_ds.py`, `apply.py`,
  `pull_results.py`), běží přes `python.exe`, protože přihlášení je ve Windows. `pull_results.py` proto
  musí zapisovat bajty s LF a hash porovnat se zdrojem; test na to patří do kroku 12.
- Jediný interpret pro všechno je jednodušší: jen WSL by znamenalo druhé přihlášení k AWS ve WSL, jen
  `python.exe` by šlo proti `CLAUDE.md`.

### N1. Číslo účtu v testech
`CLAUDE.md` i `docs/lab-settings.md` chtějí `<ACCT>`, `project50` používá ukázkové číslo z dokumentace AWS,
`111122223333`. Není ověřené, jestli Terraform s mock providerem přijme v ARN text `<ACCT>`.

- **Doporučení:** zůstat u `<ACCT>` a předem schválit náhradu: když ho první golden test odmítne, použije se
  v testech Terraformu právě `111122223333` a nic jiného. Potom se upraví `CLAUDE.md`, `docs/lab-settings.md`
  a agent brány.
