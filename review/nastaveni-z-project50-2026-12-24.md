# Nastavení převzaté z project50 pro Briefy 16 až 20

Stav k 24. 12. 2026. Vlastník chce pro všechny briefy převzít nastavení AWS, GitHubu a Terraformu z `project50` a mít příkazy psané pro bash. Tento soubor říká, co z toho v `project52` už platí, co chybí a co se nepřebírá.

Přečteno z pracovního stromu `project50` (není připnutý, viz rozhodnutí 3): `CLAUDE.md`, `.claude/settings.json`, `.gitignore`, `.gitattributes`, `.pre-commit-config.yaml`, `.gitleaks.toml`, `.terraform-version`, `.python-version`, `bootstrap/providers.tf`, `infra/providers.tf`, oba `backend.hcl.example`, tři workflow v `.github/workflows/` a pasáže o příkazech v `docs/release.md`.

Pořadí platnosti se nemění: `CLAUDE.md`, `ds-interfaces-v1.md`, `reference-ds-stack.md` a schválený `docs/lab-settings.md` mají přednost. Kde `project50` říká něco jiného, je to níže jako otázka pro vlastníka, ne jako změna.

## 1. Příkazy pro vlastníka

Pravidlo je v `CLAUDE.md` obou projektů. `project50` ho má podrobněji a s příklady (`CLAUDE.md`, oddíl AWS; `docs/release.md`).

- Příkaz se píše pro shell, ve kterém ho vlastník spustí. Panel Terminal v aplikaci Claude otevírá WSL bash. Žádná syntaxe PowerShellu ani `cmd`.
- Nástroje z Windows se volají s `.exe`: `aws.exe`, `terraform.exe`, `python.exe` z virtuálního prostředí; `project50` tak místy volá i `gh.exe` a `git.exe`.
- Cesty jsou `/mnt/c/...`. Příkazy se spouštějí z kořene repozitáře: `cd /mnt/c/pokusy/project52`.
- Profil dostane nástroj jen na jeden příkaz, nikdy přes `export`:
  `WSLENV=AWS_PROFILE AWS_PROFILE=<profil> terraform.exe -chdir=<root> init -backend-config=backend.hcl`
- Interpret projektu má v `project50` proměnnou a volá se s `-I`:
  `PY=/mnt/c/pokusy/project50/.venv/Scripts/python.exe`, potom `"$PY" -I tools/<nástroj>.py ...`
- Bezpečnostní nástroje (gitleaks, pre-commit, tflint, trivy) jsou nainstalované ve WSL v `~/.local/bin`, na Windows `PATH` nejsou. Volají se bez `.exe`.
- Blok příkazů je označený jako `bash`. Víceřádkový příkaz pokračuje zpětným lomítkem.
- Platí to pro plány, README, runbooky, předávky i pro příkazy, které session napíše vlastníkovi v konverzaci.

Z pravidel `project52` k tomu patří: výstup, který se ukládá nebo předává, nesmí nést číslo účtu, ani uvnitř ARN nebo chybové hlášky.

Stav plánů 24. 12. 2026: bloky příkazů má jen `brief-20/PLAN.md` (příloha s ručním testem 2) a jsou v tomto tvaru. Ostatní plány popisují kroky vlastníka slovy.

## 2. Co v project52 už platí stejně

| Oblast | Nastavení | Kde je v project52 |
|---|---|---|
| AWS | Region jen `eu-north-1`; značky `Project`, `Repo`, `ManagedBy` | `docs/lab-settings.md` |
| AWS | Identita session je `claude-ro` (profil `default`, jen čtení), pro kontroly a `terraform plan -lock=false` | `CLAUDE.md` |
| AWS | Jen vlastník: `terraform apply` a `destroy`, `tools/apply.py`, sonda, profily admin, apply a operator, `~/.aws/config`, konzole | `CLAUDE.md`, `.claude/settings.json` |
| AWS | Session nečte přihlašovací údaje ani cache SSO a CLI a netiskne proměnné `AWS_*` | `CLAUDE.md`, `.claude/settings.json` |
| Terraform | `1.17.0` v `.terraform-version`, `required_version = "~> 1.17"` | `docs/lab-settings.md`, `.terraform-version` |
| Terraform | Provider AWS `>= 6.75.0, < 7.0.0`, commitnutý lock file | `docs/lab-settings.md` |
| Terraform | `backend "s3" {}`, hodnoty z necommitovaného `backend.hcl`, commituje se jen `backend.hcl.example` | `docs/lab-settings.md`, `.gitignore` |
| Terraform | State bucket `tfstate-<ACCOUNT_ID>-eu-north-1`, `encrypt = true`, `use_lockfile = true` | `docs/lab-settings.md` |
| Terraform | Kontroly: `fmt -check -recursive`, `init -backend=false -lockfile=readonly`, `validate`, `test` s mock providerem | `CLAUDE.md`, `docs/lab-settings.md` |
| GitHub | Veřejný repozitář; ruleset `main-protection`; pull request; jen rebase; povinný check | `docs/lab-settings.md` |
| GitHub Actions | `ubuntu-24.04`, `timeout-minutes`, `permissions: contents: read`, `persist-credentials: false` | `docs/lab-settings.md` |
| GitHub Actions | Stejná SHA akcí `checkout`, `setup-python` a `setup-terraform` | `docs/lab-settings.md` |
| GitHub Actions | `concurrency` na workflow; běh na `main` se neruší | `docs/lab-settings.md` |
| GitHub Actions | Povinný check bez AWS: job selže, když najde proměnnou `AWS_*` | `docs/lab-settings.md` |
| Git | Commity s adresou noreply; konce řádků LF (`.gitattributes`); obecná část `.gitignore` | `CLAUDE.md`, kořen repozitáře |
| Oprávnění session | Zakázané příkazy v `.claude/settings.json`: seznam `project52` obsahuje všechna obecná pravidla `project50` | `.claude/settings.json` |
| Python | 3.12, závislosti připnuté s hashi | `CLAUDE.md` |

## 3. Co project50 má a project52 ne

Všechno jsou soubory Briefu 16 mimo `brief-NN/`, takže změnu navrhne session Briefu 16 a schválí vlastník.

| # | Co | Návrh |
|---|---|---|
| P1 | Podrobné pravidlo o příkazech pro vlastníka s příklady (oddíl 1). `docs/lab-settings.md` o příkazech nemluví. | Doplnit do `docs/lab-settings.md` oddíl „Commands for the owner". |
| P2 | `pre-commit` s gitleaks: `.pre-commit-config.yaml` a `.gitleaks.toml`. Pravidla hledají ARN s číslem účtu, dvanáctimístné číslo, číslo účtu ve jménu a e-mailovou adresu. Běží ve WSL před každým commitem vlastníka. | Převzít do commitu 0. Výjimky v `.gitleaks.toml` nepřebírat naslepo: každá je v `project50` přesná doložená hodnota. `pre-commit install` je krok vlastníka. |
| P3 | Po každém sloučení pull requestu zkontrolovat e-maily autorů nových commitů; slučuje se `gh pr merge --rebase`. | Doplnit do `docs/lab-settings.md`, oddíl GitHub repository. |
| P4 | Kterou identitu profil má, zjišťuje session voláním `sts get-caller-identity`; nikdy nespouští `aws configure`. | Doplnit do `docs/lab-settings.md`, oddíl AWS. `aws configure` už `.claude/settings.json` zakazuje. |
| P5 | Jména profilů vlastníka v příkazech. `project50` jmenuje `tf-admin`, `rl-apply` a `rl-operator`; `docs/lab-settings.md` jména profilů pro `project52` neuvádí a příloha Briefu 20 používá zástupný text. | Otázka pro vlastníka: jaká jména profilů mají příkazy v `project52` uvádět. |
| P6 | Interpret v příkazech vlastníka. `project50` volá z WSL `python.exe` z virtuálního prostředí Windows; `CLAUDE.md` v `project52` chce generátory a datové nástroje spouštět ve WSL kvůli koncům řádků. | Otázka pro vlastníka: `python.exe` z `.venv`, nebo Python přímo ve WSL. Rozhoduje o tom, jestli hashe sedí. |

## 4. Co se nepřebírá

| # | project50 | project52 | Proč zůstává project52 |
|---|---|---|---|
| N1 | Testy používají číslo účtu `111122223333`. | Testy používají `<ACCT>`. | Tak to říká `CLAUDE.md` i schválený `docs/lab-settings.md`. Plán Briefu 16 vede jako riziko, že Terraform text `<ACCT>` v ARN nepřijme; kdyby se to potvrdilo, je hodnota z `project50` hotová náhrada. Rozhodne vlastník. |
| N2 | Jedno zkušební volání modelu na jedné úloze smí session udělat sama; plnou živou evaluaci spustí, když ji vlastník požádá. | Každé živé volání jde přes `evals-live.yml` a spouští ho vlastník. | `CLAUDE.md`, oddíl Live model calls. |
| N3 | Po každé změně Terraformu i `plan` se shrnutím a odhadem ceny. | Po každé změně `fmt`, `init`, `validate`, `test`; shrnutí plánu a odhad ceny před apply. | `CLAUDE.md`. Rozdíl je jen v tom, kdy se `plan` pouští. |
| N4 | `Repo = project50`, klíč stavu `<projekt>/<root>/terraform.tfstate`, vlastní seznam cest bezpečnostní brány, výjimka `infra-agent/agent.auto.tfvars`. | `Repo = project52`, klíč `project52/brief-NN/<root>/terraform.tfstate`, seznam cest z `CLAUDE.md`. | Hodnoty jednoho projektu. |
| N5 | Zákazy pro nástroje `probe_ai`, `triage.py`, `agent_switch.py`, `drill.py`, `label.py` a přesun endpointu. | Zákazy pro `probe_ds.py`, profily `rl-ds*`, holdout bucket, `bedrock-runtime`, `empty_buckets`. | Nástroje jednoho projektu. |

## 5. Co má udělat která session

- **Všech pět:** příkazy pro vlastníka psát podle oddílu 1, v plánu i v konverzaci. Do plánu zapsat, že se tím řídí i README, runbooky a předávky.
- **Brief 16:** navrhnout vlastníkovi znění bodů P1 až P4 a po jeho souhlasu je zapsat; body P5, P6 a N1 mu předložit k rozhodnutí.
- **Brief 20:** příloha s ručním testem tvaru odpovídá; zbývá otázka P5 (jméno profilu) a P6 (příloha volá `python3` z WSL).
