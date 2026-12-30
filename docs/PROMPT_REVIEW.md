# 슈퍼 프롬프트 검토

확인일 2026-12-28. 무료 조건은 바뀔 수 있어 근거 링크를 함께 둡니다.

## 결론

- **원안 그대로는 PC를 끄면 진행되지 않습니다.** 매일 사람이 PixVerse 웹에서 영상을 만들고, 내려받고, 올려야 합니다.
- **생성 단계를 바꾸면 영상 완성까지는 PC 없이 됩니다.** 틱톡 게시까지 자동으로 하려면 Buffer 무료 계정을 연결합니다.
- **우리가 만든 앱으로는 틱톡에 공개로 자동 게시할 수 없습니다.** 틱톡이 개인용 앱을 심사에서 받지 않기 때문입니다. 대신 틱톡과 연동되는 게시 서비스 Buffer를 거칩니다.

## 바꾼 부분

| 원안 | 문제 | 바꾼 방식 |
|---|---|---|
| PixVerse 무료 웹에서 수동 생성 | 매일 사람이 필요함. 약관상 무료 결과물은 비상업 용도로만 사용 가능 | 오픈 모델 Wan 2.2(Apache-2.0)를 Hugging Face ZeroGPU 무료 쿼터로 호출. PixVerse 수동 모드는 선택지로 유지 |
| 조랭이 사진을 바로 영상으로 | 영상 모델은 입력 사진을 첫 화면으로 씀. 차에 앉은 사진으로는 주방 장면이 나오지 않음 | 먼저 조랭이 사진 3장을 참고해 장면 사진(키프레임)을 만들고, 그 사진을 움직이게 함 |
| Cloudflare R2에 저장 | 무료 한도 안에서도 결제 수단을 등록해야 함 | Hugging Face 비공개 데이터셋(무료 100GB) |
| 네거티브 프롬프트로 결함 방지 | 무료로 돌릴 수 있는 4스텝 모델은 guidance 1이라 네거티브가 거의 듣지 않음 | 꼭 지킬 조건을 긍정문에도 적음 |
| 10개 항목을 사람이 검수 | 매일 사람이 필요함 | 수치 검사 5가지와 Gemini 무료 등급 심사(맨살 노출과 귀 색을 더해 12개 항목). 불합격이거나 심사하지 못하면 보류 |
| 항상 한 장면 | 참고 영상의 요리는 장면이 이어짐 | 춤은 한 장면 5초, 요리는 준비 → 만들기 → 완성 3장면 약 10초 |
| 소리 언급 없음 | 생성 영상은 무음 | CC0 음원에서 장면 분위기에 맞는 구간을 골라 넣음 (`config/music.yaml`) |
| TikTok API로 게시 | 아래 참고 | Buffer 공식 API로 자동 게시. 연결 전에는 알림을 받고 직접 게시 |

그대로 둔 것: 유료 API 금지, 웹 자동 조작 금지, 30일 중복 방지, 재생성은 사용자가 결정, 워터마크 제거 금지, AI 표시, 사진·영상 커밋 금지.

## 틱톡

**결론: Buffer 무료 플랜으로 자동 게시합니다.** 2026-12-28에 공식 문서로 확인한 내용입니다.

- 무료 플랜에 API가 포함됩니다. 채널 3개, 채널마다 예약 10개, 채널마다 한 달 요청 1,000회입니다([요금](https://buffer.com/pricing), [요청 한도](https://developers.buffer.com/guides/api-limits.html)). 한도를 넘으면 오류가 나고, 추가 크레딧은 직접 사야만 쓰입니다.
- 틱톡 채널은 `automatic` 게시를 지원합니다([예약 안내](https://developers.buffer.com/guides/posts-and-scheduling.html)). 영상은 기본값이 전체 공개입니다([틱톡 안내](https://support.buffer.com/articles/using-tiktok-with-buffer-oGEroY9Of2)).
- 영상 파일을 직접 보낼 수 있어 공개 주소가 필요 없습니다([영상 업로드](https://developers.buffer.com/guides/hosting-media.html)).
- AI 생성 표시(`isAiGenerated`)를 게시물마다 켤 수 있습니다. 이 프로젝트는 항상 켭니다.

아래는 우리 앱으로 직접 연결할 때의 조건입니다.


- 공개 게시 API(Direct Post)는 심사를 통과해야 합니다. 심사 지침은 개인용 앱을 받지 않고([앱 심사 지침](https://developers.tiktok.com/docs/en/app-review-guidelines)), 본인이나 팀 계정에 올리는 도구를 허용하지 않는 예로 듭니다([콘텐츠 공유 지침](https://developers.tiktok.com/doc/content-sharing-guidelines)).
- 심사 전에는 비공개로만 올라갑니다.
- 초안 전송(`video.upload`)은 영상을 틱톡 앱 알림함으로 보내고, 사용자가 앱에서 게시합니다([초안 업로드 안내](https://developers.tiktok.com/doc/content-posting-api-get-started-upload-content)). 심사 전에는 샌드박스에 본인 계정을 등록해서 시험할 수 있습니다([샌드박스](https://developers.tiktok.com/doc/add-a-sandbox)).
- **확인하지 못한 것:** 샌드박스에서 초안 전송이 실제로 되는지, 매일 계속 써도 되는지. 그래서 기본값은 꺼짐입니다.

## 무료 한도

| 서비스 | 무료 조건 | 이 프로젝트 상한 | 넘으면 |
|---|---|---|---|
| [HF ZeroGPU](https://huggingface.co/docs/hub/spaces-zerogpu) | 무료 계정 하루 GPU 5분. 첫 사용 24시간 뒤 초기화 | 최근 24시간 240초 | 다음 실행으로 미룸 |
| [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/platform/pricing/) | 하루 10,000 Neurons | 900 (다른 자동화와 같은 계정을 쓸 때를 고려) | 다음 실행으로 미룸 |
| Gemini API 무료 등급 | 모델별 하루 요청 수 제한 | 한 실행에 8회 | 심사하지 못함 → 보류 |
| [HF 비공개 저장소](https://huggingface.co/docs/hub/storage-limits) | 100GB | 영상 1개 약 5MB | - |
| GitHub Actions | 공개 저장소 무료 | 하루 3회 예약 | - |

예약량 계산(실측 배율 1.5 포함): 춤 5초 약 76초, 요리 3장면 약 153초.

PixVerse 근거: [이용약관](https://pixverse.ai/en/terms-of-service) (2026-12-04 갱신분에서 확인). 다시 쓰기 전에 최신 약관을 확인하세요.
