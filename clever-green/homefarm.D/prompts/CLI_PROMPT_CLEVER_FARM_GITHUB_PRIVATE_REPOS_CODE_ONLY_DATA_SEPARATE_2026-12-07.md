# CLEVER-FARM — code of homefarm A, B, C, D on GitHub (private); data and models stored separately

Date: 2026-12-07 (replaces `CLI_PROMPT_CLEVER_GREEN_GITHUB_PRIVATE_REPO_SECRET_SCAN_FIRST_PUSH_2026-12-07.md`,
which uploaded `homefarm.D` only — do not run that one)
Root: `C:\Users\sho36\OneDrive\작업물저장소\홈팜\`
Folders in scope: `homefarm.A`, `homefarm B`, `homefarm.C`, `homefarm.D`
Kind: inspect → propose → owner yes → upload. Two stops for the owner.

Run this **alone**: no other prompt may be editing any of these four folders. Finish or pause
running prompts first and commit their work.

## 0. Owner decisions

| Topic | Decision |
|---|---|
| What goes to GitHub | **The code** of homefarm A, B, C and D (source, configs, docs, prompts, tests, small fixtures). Private repositories. |
| Data and models | **Not on GitHub.** Photos, labels, datasets, training runs, model weights go to a separate storage place; the repository holds only a pointer (README section + a small manifest with names, sizes, sha256, where they are). |
| `.env.local` and keys | **Not uploaded.** Only `.env.example` files with variable names. Real keys stay on the laptop / in a password manager. Same for `farm_env.bat`, `api.txt` and anything like them. |
| Public | No. Everything private. Making anything public is a later, separate owner decision. |
| D52 | Replaced: code goes to GitHub (private). Record the new decision in `homefarm.D/docs/decisions.md` (next free D number) and a matching note in C's decision file if it has one. Keep D52's text. |

## 1. Rules that stay

- Never write a key, token or password into a file, log, commit or chat. Never open `api.txt`.
- **The owner signs in to GitHub himself.** Do not ask for a token, do not store one, do not create accounts.
- Do not delete or rewrite any existing git history without the owner's yes.
- Data folders are read-only: do not move, rename or delete data. Uploading data elsewhere happens
  only after the owner picks the place (§4).
- No deploy, no CI, no Vercel, no GitHub Actions.

## 2. Inspect (no changes yet)

Write `homefarm.D/docs/80_github_upload_check.md` (Korean, plain words) with:

1. **Existing git state of each folder**: is it a git repository, where is its git directory
   (D's is `C:\homefarm_data\clever_green_dev\git`), any remote already set (C's `alocasiafarm/alocasia-farm`
   came from GitHub `fish-444/non-competitive` — say whether it is a nested repository), branches,
   number of commits.
2. **Size per folder**, split into code vs data: total size, and the biggest subfolders. Name every
   folder that is data (photos, labels, datasets, `data/`, `runs/`, `models/`, `_ref/`, Kaggle
   outputs, Simulink caches like `slprj/`, `*.slxc`, renders, GIFs/videos over 10 MB).
3. **Secrets** in current files **and in every commit of every existing history**: `.env*`, keys,
   tokens, `sb_secret_` / `service_role`, Kakao REST/admin keys, Roboflow keys, Kaggle keys, SSH
   keys, Pi passwords, Wi-Fi passwords, JWTs, connection strings. Use `gitleaks` (installing it as a
   standalone tool for this check is approved); otherwise `git log -p --all` plus `grep` over the
   tree, and say which method was used. Publishable keys and project URLs: list, not blockers.
4. **Personal content** that matters only if made public later: own photos, local paths with the
   Windows user name, Pi host/user names, IDs.

## 3. Propose — then stop for the owner

Propose, in the same document:

- **Repository layout.** Recommended: two private repositories matching the two tracks on the
  project page —
  - `clever-green`: `homefarm.C` + `homefarm.D` (phone-photo analysis + web service)
  - `clever-garden`: `homefarm.A` + `homefarm B` (device + virtual mockup)
  Give the alternative (one repository, or one per folder) and its trade-off in one line each.
  Say how each folder's existing history is kept (e.g. subtree merge vs fresh start) and what is
  lost in each way.
- **`.gitignore` per repository**: data folders, weights (`*.pt`, `*.pth`, `*.onnx`, `*.safetensors`),
  `node_modules/`, `.next/`, venvs, caches, `.env*` (keep `.env.example`), `farm_env.bat`, `api.txt`,
  `*.db`, `.claude/settings.local.json`, Simulink build output, large renders.
- **Data and model storage** — two or three options with trade-offs for this owner (private by
  default, cost, size limit, how a model file is fetched by the scan server later):
  for example a private Hugging Face repository for weights, Google Drive for photo datasets,
  a private Kaggle dataset (C already uses Kaggle). Include the measured sizes from §2.2.
  Do not upload any data in this prompt.
- **If a real secret is found in any history:** stop. Report which secret, where, whether it is
  still valid, and the two options: (a) the owner re-issues the key in its dashboard and the
  history goes up as is, (b) a fresh first commit for that folder (old history kept on this PC).
  Recommend; do not choose.

**Stop here and report.** Wait for the owner's answers on: layout, history handling, storage place,
and (if any) the secret options.

## 4. After the owner's yes

1. Apply the `.gitignore` files. Untrack (`git rm --cached`) anything tracked that should be ignored;
   list it. Nothing is deleted from disk.
2. Write in each repository's `README.md`: what is in it, how to run it (short; link to detailed
   docs), the environment variables by **name** only, and a **"데이터와 모델"** section pointing to
   the storage place chosen by the owner (or "위치 정하는 중" if not yet uploaded).
3. Add `DATA_MANIFEST.md` (or `.json`) per repository: each data folder / weight file that is
   not in the repository, with size, sha256 for weight files, and where it lives.
4. Show the signed-in GitHub account and repository names; wait for "ㅇㅇ".
5. Create the **private** repositories, add remotes, push the main branch only.
6. Open each repository page and confirm: private; code present; no `.env.local`, no weights,
   no data folders, no file over 50 MB.

## 5. Report (Korean, plain words)

1. Check table (git state, sizes, secrets, ignored items, personal content).
2. Repository addresses, all private.
3. What stayed off GitHub and where it is now (still on the laptop until the storage step).
4. Checklist for "public later".
5. Decision number(s) added and the D52 change.
