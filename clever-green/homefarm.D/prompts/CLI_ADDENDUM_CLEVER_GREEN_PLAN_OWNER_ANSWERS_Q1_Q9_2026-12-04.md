# CLI ADDENDUM — CLEVER-GREEN plan: owner answers to Q1–Q6, Q8, Q9 (2026-12-04)

Read after your Phase 1 report and `homefarm.D/docs/40_clever_green_gap_plan.md` (§11). Record these in `docs/decisions.md` as **D43–D50** (continuing your numbering, D34–D42 already used) and update the plan where an answer changes it. **Still no code, no install, no account creation.** Update the documents, report in Korean, stop.

## Answers

| # | Plan question | Decision |
|---|---|---|
| D43 | Q1 Kakao email | **Start without email.** Omit `account_email`; enable "Allow users without an email" in the Supabase Kakao provider. Consent items: nickname only. Biz App conversion is revisited when billing is connected. Closes D37. |
| D44 | Q2 Service name | **CLEVER-GREEN** everywhere the user sees a name (app screens, Kakao app name / consent screen, PWA name later). Replace "홈팜" in the UI plan; folder names stay as they are. |
| D45 | Q3 Code location | **Inside `homefarm.D\`** (the owner chose this over the recommended repo outside OneDrive). Because this folder is synced by OneDrive: propose, with trade-offs and recommendation first, how to keep the Node package folder and build output from being synced or corrupted (check the official OneDrive and Node/pnpm/npm documentation; do not assume a method works — say how it is verified on this PC), where `.gitignore` sits, and what the owner should watch for (sync conflicts, slow installs). If you find no safe way, say so plainly and put the question back to the owner. GitHub private repo is still used for backup. |
| D46 | Q4 Supabase projects | **Two projects from the start** (development and production), Seoul region if the dashboard offers it. Plan: how schema and RLS changes move from dev to prod (migrations in the repo), which keys go where, and note that this uses the whole free-plan project allowance. |
| D47 | Q5 Functions only in the old screen | **Move all five to the new screens** (pot position assignment, shelf calibration, multi-photo perspective correction, light layout optimisation, moving leaves between plants). Add them to the screen-move order in §7 with your recommended position (after 3D / scan unless a dependency says otherwise), and list for each what backend endpoints it needs. `/legacy` stays only until they are moved. |
| D48 | Q6 Account deletion | **Delete everything immediately** (rows and Storage files of that user, and unlink Kakao). Plan the order of deletion and how it is verified; the "unlink Kakao" call was marked unverified in your report — verify it against the official Kakao document or mark it still open. |
| D49 | Q8 Watering due date | **Computed in the frontend**, so it shows when the laptop backend is off. Port the logic of `watering.py` with tests that compare the new result against the Python result on the same inputs; keep the "잠정 프로필" label. |
| D50 | Q9 Phone testing | **Quick Tunnel only during phone tests.** `cloudflared` install is approved for that purpose when the phase that needs it starts; the tunnel is never left running, and its URL is never written into a file that is committed. |

## Still open (ask in your report, short)

- **Q7 Backup** — your §8-2 proposal vs another way.
- **Q10 Accounts** — the order you proposed (Supabase and GitHub first, Kakao Developers now that the name is fixed, Vercel before phone tests); the owner creates them and keeps keys out of chat and files.
- Anything D45 or D47 newly raises.

## Report (Korean, short)

1. 바꾼 문서와 바뀐 절.
2. D45 (OneDrive 안에 두는 방법) 제안과 확인 방법.
3. D47 로 늘어난 화면 이전 순서.
4. 남은 질문.
5. 첫 구현 단계(1-A)를 시작하려면 사용자가 준비할 것 목록.

Then stop and wait for "go".
