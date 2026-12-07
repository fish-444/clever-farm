# CLEVER-GREEN — put `homefarm.D` on GitHub (private), after a secret scan

Date: 2026-12-07
Where: `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D` (git directory: `C:\homefarm_data\clever_green_dev\git`, D52)
Kind: check, then one upload. Small.

Run this **alone**: not beside any other prompt that edits files in `homefarm.D`.
Finish or pause the running prompts first (scan edge fix, recovery/watering/README, 3D viewer)
and commit their work, so the upload contains a clean, finished state.

## 0. Owner decision

- **Change D52.** The code of `homefarm.D` (CLEVER-GREEN) goes to a GitHub repository, for an
  off-laptop backup and a link to share on the project page. Record the new decision under the
  next free D number and mark D52 as replaced by it (keep D52's text).
- **Private first.** The repository is created **private**. Making it public is a separate step
  the owner takes later, after reading the report (§5). Do not make it public.
- Only `homefarm.D`. `homefarm.C`, `homefarm.A`, `homefarm B` and data folders are not uploaded.
- No Vercel, no CI, no deploy, no GitHub Actions in this prompt.
- OneDrive sync stays off (D51).

## 1. Rules that stay

- Never write a key, token or password into a file, log, commit or chat. Never open `api.txt`.
  Never commit `farm_env.bat`.
- **The owner signs in to GitHub himself** (`gh auth login` in a terminal he types into, or the
  browser). Do not ask for a token, do not store one, do not create a GitHub account.
- Show which GitHub account is signed in and the exact repository name, and wait for the owner's
  "ㅇㅇ" before creating the repository. Proposed name: `clever-green`.
- Do not rewrite or delete the existing git history on this PC without the owner's yes (§3).

## 2. Check before anything leaves the laptop

Write the results to `docs/80_github_upload_check.md` (Korean, plain words).

1. **Secrets in the current files.** Look for anything that looks like a key, token, password,
   private key or connection string: `.env*`, `web/.env.local`, `*.pem`, `*.key`, Supabase secret
   or service keys (`sb_secret_`, `service_role`), Kakao REST / admin keys, Roboflow keys, JWTs,
   `postgres://` URLs with a password. Publishable keys and the Supabase project URL are public by
   design; list them but they are not a blocker.
2. **Secrets in the whole git history**, not just the current files (every commit, every branch).
   Use `gitleaks` if it is installed; installing it as a standalone tool for this check is
   approved. If it cannot be installed, use `git log -p --all` with the same patterns and say which
   method was used.
3. **`.gitignore`.** Make sure these are ignored and not tracked: `.env*` (keep `.env.example`),
   `node_modules/`, `.next/`, Python venvs, `__pycache__/`, `.pytest_cache/`, `*.db`, model weights
   (`*.pt`, `*.onnx`, `clever_green_models/`), `supabase/.temp/`, `.claude/settings.local.json`,
   anything under `C:\homefarm_data`. If a file that should be ignored is already tracked, untrack
   it (`git rm --cached`) and list it.
4. **Big files.** List every tracked file over 10 MB. Anything over 50 MB is a blocker (GitHub
   warns at 50 MB and refuses over 100 MB). `rig_3d.gif` and the demo photos: list size and say
   whether they are needed in the repository.
5. **Personal content.** List what someone would see if the repository were made public later:
   the owner's own plant photos under `mockup/demo/`, local paths with the Windows user name,
   Kakao app id, Supabase project ref, screenshots in `docs/ui_screens/`. Not a blocker for a
   private repository; it is the owner's checklist for "public later".

## 3. What to do with the findings

- **Nothing found in the history** → go to §4.
- **A real secret found in the history** → **stop before uploading.** Report: which secret, which
  commit, whether it is still valid. Then present two options for the owner to choose:
  (a) the owner rotates (re-issues) that key in its dashboard, and the history is uploaded as is;
  (b) start a fresh history: one new first commit with the current, clean files (old history kept
  on this PC only). Recommend (a) **plus** (b) if the key cannot be rotated. Do not choose yourself.

## 4. Upload

1. `README.md`: add a short "처음 받아서 실행하기" part — what to install, which environment
   variables are needed (names only, from `web/.env.example` and `docs/60_scan_server_deploy.md`),
   that model weights are not in the repository and where they come from, and how to start the web
   and the scan server. Keep it short; link to the detailed docs.
2. Commit any changes from §2 and §4.1.
3. After the owner's "ㅇㅇ" on account and name: create the **private** repository, add it as
   `origin`, push the main branch. Push no other branches unless the owner asks.
4. Open the repository page and confirm: private, the files are there, `.env.local` and weights
   are not.

## 5. Report (Korean, plain words)

1. The check table from §2 (secrets now / in history / ignored files / big files / personal content).
2. The repository address and that it is private.
3. What would need cleaning before making it public (from §2.5), as a short checklist.
4. What the owner can now do with it: invite someone to read it, put the link on the Notion page
   (it opens only for people with access while private), connect Vercel later.
5. New decision number and the D52 change.
