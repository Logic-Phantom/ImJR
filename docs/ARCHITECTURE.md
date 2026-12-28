# 아키텍처

## 흐름

```mermaid
flowchart TD
  A[GitHub Actions 예약<br>14:10 · 16:10 · 18:40 KST] --> B[닫힌 이슈 → 게시 이력 반영]
  B --> C{오늘 작업}
  C -- 끝남 --> Z[건너뜀]
  C -- 멈춘 작업 있음 --> E
  C -- 없음 --> D[기획: 유형 · 콘셉트 · 조합<br>30일 중복 방지]
  D --> E[키프레임<br>조랭이 사진 3장 + FLUX.2 klein]
  E --> F{Gemini 심사}
  F -- 불합격 --> H[보류]
  F -- 합격 --> G[영상<br>Wan 2.2, 장면마다 1회]
  G --> I[후처리<br>1080x1920 · 30fps · 자체 음악]
  I --> J{수치 검사 + Gemini 10항목}
  J -- 불합격 · 심사 못 함 --> H
  J -- 합격 --> K[게시 준비]
  H --> L[GitHub 이슈 알림]
  K --> L
  K -. 선택 .-> M[틱톡 앱 초안함]
  L --> N[휴대폰에서 확인 후 틱톡 게시<br>이슈 닫기]
```

## 저장 위치

| 무엇 | 어디 | 공개 여부 |
|---|---|---|
| 코드·설정 | 이 저장소 `main` | 공개 |
| 작업·이력·사용량 장부 | 이 저장소 `state` 브랜치 | 공개. 사진·영상·비밀 값 없음 |
| 조랭이 사진, 키프레임, 영상 | HF 데이터셋 `imjr-assets` | **비공개.** 공개로 바뀌어 있으면 실행을 멈춤 |
| 토큰·키 | GitHub Secrets | 비공개 |

```text
imjr-assets
├─ refs/jorangi/{face,sit,front,lie}.jpg     기준 사진 사본 (위치 정보 제거)
├─ jobs/<작업>/                              manifest.json, prompt-ko/en.txt, keyframe_N.png, source_N.mp4
├─ inbox/<작업>/source.mp4                   PixVerse 수동 모드에서 직접 올리는 곳
├─ final/<작업>/master.mp4                   완성본
└─ secrets/tiktok_token.enc                  틱톡 초안 전송을 켰을 때만 (암호화)
```

## 작업 상태

`PLANNED → KEYFRAME_READY → SOURCE_READY → READY → POSTED`

- `WAITING_SOURCE`: PixVerse 수동 모드에서 영상을 기다림
- `SENT_TO_TIKTOK`: 틱톡 초안함으로 보냄
- `HOLD`: 검수 보류. 영상은 남아 있어 직접 보고 게시할 수 있음
- `FAILED`: 4번 시도했거나 3일이 지남
- `REJECTED`: 이슈를 '계획 없음'으로 닫음

단계마다 파일과 상태를 저장합니다. 중간에 멈추면 다음 실행이 그 자리에서 이어 가고, 이미 만든 장면은 다시 만들지 않습니다.

## 데이터 구조

기존 자동화들처럼 DB 서버 없이 `state` 브랜치의 JSON을 씁니다.

| 원안 테이블 | 실제 위치 |
|---|---|
| `pet_profiles` | `config/pet_profile.yaml` |
| `animal_video_jobs` | `state` 브랜치 `animal_video_jobs.json` |
| `animal_video_history` | `state` 브랜치 `animal_video_history.json`. 작업·플랫폼마다 한 줄이라 중복 게시를 막음 |
| (추가) 무료 한도 장부 | `state` 브랜치 `usage_ledger.json`. 요청하기 **전에** 적음 |

## 오류 처리

| 상황 | 처리 |
|---|---|
| 기준 사진 없음 | 멈춤. 쿼터를 쓰지 않음 |
| 저장소 접근 실패 | 권한 문제는 멈춤, 일시 오류는 다음 실행 |
| 무료 한도 부족, 생성 지연, 다운로드 실패 | 상태를 남기고 다음 실행 |
| 깨진 MP4, 길이 초과, 비율 오류, 같은 영상 | 보류 |
| 틱톡 업로드 중단 | 영상은 유지하고 직접 게시로 안내 |
| 틱톡 전송 여부가 불확실 | 다시 보내지 않음 |
| 틱톡 권한 부족 | 직접 게시로 안내 |
| 알림 실패 | 다음 실행에서 다시 알림 |

## 기존 자동화에서 가져온 방식

| 방식 | 출처 |
|---|---|
| `state` 브랜치 저장, 백업 예약 시간, 이미 끝났으면 건너뛰기 | 페이스북·인스타그램 자동화 |
| ZeroGPU 하루 80% 상한과 장부, 쿼터 오류는 재시도 없이 미루기 | 인스타그램 자동화 |
| Cloudflare FLUX.2 호출 방식 | 유튜브 자동화 |
| 공통 실행 요약 `run-summary.json` | 기존 자동화 공통 형식 |

기존 저장소의 파일은 하나도 바꾸지 않았습니다. 이 프로젝트가 실패해도 다른 채널에는 영향이 없습니다. 단, Cloudflare 키를 같은 계정으로 쓰면 하루 무료 한도를 나눠 씁니다.

## 새 공급자 추가

공식 문서에서 무료 조건과 자동화 허용을 확인한 뒤 `imjr/providers/`에 클래스 하나를 만들고 `imjr/providers/__init__.py`에 등록합니다. 필요한 함수 모양은 그 파일 맨 위에 있습니다.
