# 분석 서버를 Cloud Run 에 올리기 — 등록 전용 출시 (준비만, 2026-12-11)

이 폴더의 파일은 **준비물**입니다. 계정 만들기·결제·배포는 소유자님이 합니다. Claude 는 소유자님의 "네" 없이 배포하지 않습니다.
값이 정해지지 않은 곳은 `<...>` 로 남겼습니다.

## 이미지에 들어가는 것 / 안 들어가는 것

| 들어감 | 안 들어감 |
|---|---|
| `api/` 서버 코드 8개 파일 | 테스트, 웹, 문서 |
| `phone_analysis/__init__.py`, `shape_suggest.py` (모양 단계) | homefarm.C 의 나머지 (측정, SAM, Roboflow, alocasia-farm, 데이터) |
| plant finder v1, 모양 머리 v2, BioCLIP 2 (약 1.7 GB) + `manifest.json` | 잎 v14, 캐노피 v14, 잎 단계 분류기 |
| 공개 값 2개는 **환경 변수로** (이미지에 없음) | 키·토큰·`.env` 파일 |

- 캐노피 v14 를 같이 넣으려면 (`SCAN_FINDER=v14` 도 되게) `stage.py --with-v14`. 기본은 넣지 않음 — 소유자 결정.
- 새 finder 가 나오면: 모델 폴더에 새 폴더 + `manifest.json` 만 바꾸고 다시 `stage.py` → 이미지의 가중치 층만 바뀜.

## 빌드는 Google Cloud Build 로 (소유자 결정 2026-12-11 — 이 PC 에 Docker 를 설치하지 않음)

`stage.py` 가 OneDrive 밖에 빌드 폴더를 만들고 (가중치 sha256 확인), 그 폴더를 Cloud Build 에 올려 Google 쪽에서 이미지를 만듭니다.
그래서 **배포 전에 이 PC 에서 4 GiB / 2 GiB 로 재지 못합니다.** 첫 배포는 시험 배포로 보고, 웹에 연결하기 전에 시간·메모리를 잽니다.

## 소유자님 순서

1. Google Cloud **프로젝트 만들기** → **결제 계정 연결**.
2. **예산 알림**: Billing → Budgets & alerts → 금액 `<소유자 입력>`, 50·90·100 % 메일. 알림은 지출을 막지 않습니다 (알려 주기만 함).
3. API 켜기: Cloud Run, Artifact Registry, **Cloud Build**.
4. `gcloud` 설치 후 `gcloud auth login`, `gcloud config set project <PROJECT_ID>`.
5. 저장소 만들기 (한 번): `gcloud artifacts repositories create <REPOSITORY> --repository-format=docker --location=asia-northeast3`
6. 빌드 폴더 만들기 (폴더가 이미 있으면 먼저 비움):
   `python deploy/cloudrun/stage.py --c-path <homefarm.C master 폴더> --models C:/homefarm_data/clever_green_models --out C:/homefarm_data/homefarm_d_work/cloudrun_stage_reg`
7. 클라우드에서 빌드 + 저장 (약 1.7 GB 를 올림. 빌드 시간은 과금될 수 있음 — 가격 페이지 확인):
   `gcloud builds submit C:/homefarm_data/homefarm_d_work/cloudrun_stage_reg --tag asia-northeast3-docker.pkg.dev/<PROJECT_ID>/<REPOSITORY>/clever-green-scan:<TAG> --timeout=3600`
8. `service.yaml` 의 `<...>` 채우기 (운영 Supabase URL·publishable key, 웹 주소) → **배포 한 줄**:
   `gcloud run services replace deploy/cloudrun/service.yaml --region asia-northeast3`
9. 로그인 없이 부를 수 있게 (서버가 Supabase 토큰을 직접 확인함):
   `gcloud run services add-iam-policy-binding clever-green-scan --region asia-northeast3 --member=allUsers --role=roles/run.invoker`
10. **시험**: `<주소>/health` 가 `"ok": true`, `"shapes": {"loaded": true}` 인지 확인하고, 스캔 1–2번으로 시간을 재고 Cloud Run → Metrics 에서 메모리를 봅니다. 메모리 부족으로 죽으면 `service.yaml` 의 `memory` 를 올려 8번을 다시.
11. 괜찮으면 주소 `https://...run.app` 를 웹의 `NEXT_PUBLIC_ANALYSIS_URL` (Vercel Production) 에 넣고 웹을 다시 배포.

## 되돌리기 · 로그 · 값 바꾸기

- 되돌리기: Cloud Run → 서비스 → Revisions → 이전 리비전에 트래픽 100 %. (`gcloud run services update-traffic clever-green-scan --region asia-northeast3 --to-revisions <이전 리비전>=100`)
- 로그: Cloud Run → 서비스 → Logs. 서버는 요청·토큰·사진을 로그에 남기지 않습니다 (시작 줄과 오류만).
- 환경 변수: `service.yaml` 을 고쳐 8번을 다시 실행 (새 리비전이 생김).

## 비용 (추정 — 무료라고 말할 수 없음)

- **가격 숫자는 넣지 못했습니다.** 2026-12-11 에 Google 가격 페이지 (cloud.google.com/run/pricing, artifact-registry/pricing) 를 읽으려 했으나 표가 읽히지 않았습니다. 소유자님이 페이지에서 **Tier 2 (서울이 어느 Tier 인지도 그 페이지에서 확인)** 의 값을 넣어 주세요.
- 식: `월 비용 ≈ 스캔 수 × 스캔 1번의 청구 초 × (vCPU 2 × <vCPU-초 가격> + 메모리 4 GiB × <GiB-초 가격>) + 요청 수 × <요청 가격> + 이미지 <GB> × <저장 가격> − 무료 한도`
- 스캔 1번의 청구 초 = `/v1/scan` + `/shapes` 가 도는 시간. 노트북 CPU 로 사진 1장 16–24 초 (상자 11–12개), 그중 모양 단계가 13–17 초. Cloud Run 2 vCPU 에서는 **다시 재야** 합니다.
- **잠든 뒤 첫 요청은 시작 시간도 청구됩니다** (Google 문서 "billing settings", 2026-12-11 읽음). 시작 CPU boost 를 켜면 시작 동안 4 vCPU 로 청구됩니다.
- 웹의 미리 깨우기 (`/health`) 도 요청 1번 + 시작 시간입니다 — 스캔 화면을 열 때마다 한 번.
- min instances 를 1 로 하면 첫 스캔이 빨라지지만 **켜져 있는 시간 전체**가 청구됩니다.

## 소유자님이 정할 것

메모리 (4Gi / 그 이상), max instances, 예산 알림 금액, 시작 CPU boost, 캐노피 v14 를 넣을지, 바쁜 시간에 min instances 1.
