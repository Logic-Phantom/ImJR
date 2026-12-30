# ImJR · 조랭이 AI 숏폼 자동화

우리 집 강아지 조랭이의 실제 사진을 기준으로 **춤추는 영상**과 **요리하는 영상**을 매일 하나씩 만드는 틱톡용 자동화입니다. 무료 한도 안에서만 동작하고, GitHub 서버에서 돌기 때문에 PC를 꺼도 됩니다.

## 하루에 일어나는 일

1. 오전에 예약된 작업이 낮 동안 돌면서 최근 30일과 겹치지 않는 장면을 고릅니다.
2. 조랭이 사진을 참고해 장면 사진을 만들고, 닮았는지 심사합니다.
3. 합격한 사진을 영상으로 만들고 음악과 화면 규격을 맞춥니다.
4. 품질을 검사하고, 완성된 영상을 보고 제목·설명·해시태그를 씁니다.
5. Buffer에 예약하고 GitHub 이슈로 알립니다. **다음 날 아침 7시 30분**에 틱톡에 자동으로 올라갑니다.

검수에서 보류된 영상은 올리지 않습니다. Buffer를 연결하기 전에는 알림을 받고 직접 올립니다([방식을 고른 근거](docs/PROMPT_REVIEW.md#틱톡)).

## 현재 상태 (2026-12-29)

| 항목 | 상태 |
|---|---|
| 자동 테스트 | 130개 통과 (외부 서비스는 가짜로 대체) |
| 댄스 영상 | **실제 완성.** 키프레임, 5초 영상, 음악, 심사, 게시 문구까지 무료로 처리 |
| 요리 영상(3장면) | 코드와 테스트만 있음. **실제 생성은 아직 안 해 봄** |
| Gemini 심사, Cloudflare 이미지, 비공개 저장소 | 실제 연결 확인 |
| GitHub 서버 실행 | 연결 점검, 완성 알림, 틱톡 게시 예약 확인. **영상 생성까지 전부 서버에서 돈 것은 아직 없음** (첫 예약 실행 때 확인) |
| 틱톡 자동 게시(Buffer) | **동작 확인.** 첫 영상이 2026-12-29 아침 예약대로 [올라감](https://tiktok.com/@im_jr59/video/7724485931473849652). Buffer 키는 2027-12-28에 만료되므로 그 전에 새로 등록해야 함 |
| 틱톡 초안함 전송 | 코드만 있음. 실제 연결 안 해 봄, 기본 꺼짐 |

설정 방법은 [docs/SETUP.md](docs/SETUP.md)에 있습니다.

## 프로젝트 구조

```text
ImJR
├─ .github/workflows/
│  ├─ daily.yml              매일 제작 (예약 3회, 수동 실행)
│  └─ ci.yml                 테스트, 사진·영상 혼입 검사
├─ config/
│  ├─ settings.yaml          비율, 무료 한도, 모델, 품질 기준
│  ├─ concepts.yaml          댄스 10개, 요리 10개, 장소·의상·카메라·빛
│  ├─ music.yaml             배경 음악의 출처·라이선스, 분위기별 곡
│  ├─ bgm/                   CC0 음악 10곡에서 자른 구간 18개
│  └─ pet_profile.yaml       조랭이 외형 설명과 기준 사진 목록
├─ imjr/
│  ├─ __main__.py            명령
│  ├─ pipeline.py            하루 작업 흐름, 이어 하기
│  ├─ planner.py             콘텐츠 고르기, 30일 중복 방지
│  ├─ prompts.py             영어 프롬프트, 한국어 요약, 게시 문구
│  ├─ providers/             생성 공급자 (Cloudflare, HF klein, HF Wan 2.2, PixVerse 수동)
│  ├─ review.py              Gemini 12개 항목 심사
│  ├─ media.py               FFmpeg 후처리, 수치 검사
│  ├─ music.py               분위기에 맞는 배경 음악 고르기
│  ├─ budget.py              무료 한도 장부
│  ├─ storage.py             비공개 저장소
│  ├─ refs.py                기준 사진 등록
│  ├─ keys.py                키 등록
│  ├─ notify.py              GitHub 이슈 알림
│  ├─ copywriter.py          완성 영상을 보고 제목·설명·해시태그 작성
│  ├─ buffer.py              Buffer로 틱톡 자동 게시
│  ├─ tiktok.py              틱톡 초안함 전송 (선택)
│  ├─ state.py               작업·게시 이력
│  └─ run_summary.py         다른 자동화와 같은 실행 요약 형식
├─ scripts/state_push.sh     state 브랜치 저장
├─ tests/                    자동 테스트
└─ docs/                     아키텍처, 프롬프트 검토, 설정
```

자세한 흐름과 저장 위치는 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)를 보세요.

## 명령

```powershell
python -m venv .venv; .venv\Scripts\pip install -r requirements.txt
```

| 명령 | 하는 일 |
|---|---|
| `python -m imjr plan --type dance` | 기획과 프롬프트만 출력 (외부 요청 없음) |
| `python -m imjr daily` | 오늘 영상 만들기 |
| `python -m imjr daily --extra` | 하나 더 만들기 (무료 한도 안에서만) |
| `python -m imjr status` | 최근 작업과 한도 사용량 |
| `python -m imjr approve <작업>` | 보류 영상 승인 |
| `python -m imjr ref-add face 사진.jpg --crop 왼쪽,위,오른쪽,아래` | 기준 사진 사본 만들기 (원본은 그대로) |
| `python -m imjr refs-upload` | 기준 사진을 비공개 저장소에 등록 |
| `python -m imjr ingest <작업> 영상.mp4 --credits 20` | PixVerse에서 만든 영상 등록 |
| `python -m imjr keys` | 키 등록 창 열기 |
| `python -m imjr doctor` | 연결 점검 |
| `python -m pytest` | 테스트 |

## 환경 변수

| 이름 | 종류 | 설명 |
|---|---|---|
| `HF_TOKEN` | Secret, 필수 | 저장과 영상 생성 |
| `GEMINI_API_KEY` | Secret, 권장 | 자동 심사. 없으면 모든 영상이 보류 |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Secret, 권장 | 키프레임 생성. 없으면 요리가 한 장면 |
| `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TOKEN_STORE_KEY` | Secret, 선택 | 틱톡 초안함 전송 |
| `BUFFER_API_KEY` | Secret, 자동 게시에 필요 | Buffer로 틱톡 게시 |
| `BUFFER_TIKTOK_NAME` | Variable, 선택 | Buffer에 틱톡 채널이 여러 개일 때 조랭이 계정 이름 |
| `TIKTOK_DELIVERY` | Variable | `manual`(기본, 직접 게시), `buffer`(자동 게시), `inbox`(초안함) |
| `VIDEO_GENERATION_MODE`, `VIDEO_PROVIDER` | Variable | `auto`, `hf_wan22`(기본) 또는 `manual`, `pixverse_manual` |
| `MAX_DAILY_VIDEO_CREDIT` | Variable | PixVerse 하루 크레딧 상한. 기본 30 |
| `FREE_VIDEO_MODE`, `ENABLE_PAID_API`, `ENABLE_BROWSER_AUTOMATION` | 고정 | `true`, `false`, `false`가 아니면 실행을 거부 |

## 지키는 원칙

- **무료만:** 유료 API를 부르는 코드가 없습니다. 요청 전에 장부로 한도를 확인하고, 부족하면 다음 실행으로 미룹니다.
- **조랭이만:** 등록한 사진이 없으면 멈춥니다. 다른 강아지 사진을 가져오지 않습니다.
- **사진 보호:** 사진과 영상은 비공개 저장소에만 둡니다. 이 저장소에 섞이면 CI가 실패합니다.
- **AI 표시:** 게시 문구에 AI 제작 고지가 항상 들어가고, 자동 게시할 때 틱톡 AI 생성 표시를 켭니다.
- **음악은 CC0만:** 상업적 이용과 재배포가 되고 출처 표기 의무가 없는 곡만 씁니다. 근거는 `config/music.yaml`에 곡마다 적습니다.
- **안전한 장면:** 칼, 불, 뜨거운 기름과 개에게 해로운 식재료를 쓰지 않습니다.

## 작업 내역

### 2026-12-30 · 배경 음악 교체

- 코드로 합성하던 단순한 음악을 실제 CC0 음원 10곡으로 바꿨습니다. 콘셉트 분위기(디스코, 힙합, 요리 등)에 맞는 신나는 구간을 고릅니다.
- 곡마다 출처, 작곡가, 원본 파일 해시를 `config/music.yaml`에 남기고, 어떤 곡을 썼는지 작업 기록의 `music`에 적습니다.
- 유료 음원 판매처 표시가 있거나 작곡가를 확인할 수 없는 곡은 뺐습니다.

### 2026-12-29 · 첫 게시 확인

- 28일에 예약한 첫 영상이 틱톡에 실제로 올라간 것을 확인했습니다.
- AutoMateHQ가 매일 제작 실행을 감시합니다(09:10 기준, 21:10까지 시작하지 않으면 알림). 틱톡에 올라갔는지는 HQ가 확인하지 않습니다.
- 아직 확인하지 못한 것: 예약 실행이 영상 생성부터 게시 예약까지 서버에서 혼자 끝내는지, 요리 영상.

### 2026-12-28 · 첫 버전

- 기존 유튜브, 인스타그램, 페이스북, 스레드 자동화를 읽고 재사용할 방식을 정리했습니다. 기존 저장소는 수정하지 않았습니다.
- 슈퍼 프롬프트를 무료·무인 기준으로 검토하고 8곳을 바꿨습니다. [검토 결과](docs/PROMPT_REVIEW.md)
- 조랭이 사진 25장 중 강아지만 나온 4장을 기준으로 골랐습니다. AI로 만든 표시가 있는 1장은 뺐습니다.
- 조랭이 키프레임과 5초 영상을 무료로 실제 생성해 품질을 확인했습니다.
- 사용자가 준 참고 영상에 맞춰 댄스는 밝은 거실 전신, 요리는 3장면 이야기로 바꿨습니다.
- 전체 코드, 워크플로, 테스트를 작성했습니다.
- 실제로 만들어 보며 고쳤습니다: 귀 색(베이지 → 흰색), 배를 덮는 댄스 의상, 심사 항목 2개 추가(맨살 노출, 귀 색), 저장소 요청 시간 제한.
- 완성 영상을 보고 게시 문구를 쓰는 기능과 Buffer 자동 게시를 추가했습니다.
- 다른 채널의 실제 게시 시각과 GitHub 예약 지연을 재서 제작 예약을 오전으로 정했습니다. 게시는 사용자 요청에 따라 다른 채널 직후인 아침 7시 30분으로 하고, 하루에 하나만 올라가게 했습니다.
- Cloudflare R2는 결제 수단 등록이 필요해 쓰지 않았습니다. R2 설정 변경은 없습니다.
