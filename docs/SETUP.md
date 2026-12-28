# 처음 설정

비밀 값은 채팅이나 파일에 적지 말고 아래 명령의 입력 창에 직접 붙여 넣습니다.

## 1. 저장소와 키 만들기

| 서비스 | 할 일 |
|---|---|
| Hugging Face (필수) | [새 데이터셋](https://huggingface.co/new-dataset)에서 `imjr-assets`를 **Private**으로 만들고, [Fine-grained 토큰](https://huggingface.co/settings/tokens/new?tokenType=fineGrained)에 `imjr-assets`의 읽기와 쓰기만 켭니다. |
| Gemini (권장) | [Google AI Studio](https://aistudio.google.com/apikey)의 키. 결제 등급이 '무료 등급'인 프로젝트여야 합니다. 없으면 모든 영상이 '검수 보류'로 옵니다. |
| Cloudflare (권장) | Workers AI 화면의 REST API에서 토큰을 만듭니다. 없으면 요리 영상이 한 장면으로 나옵니다. |

## 2. 키 등록

창이 뜨면 키를 복사하고 같은 줄의 버튼을 누릅니다. 값은 화면에 보이지 않고, 이 폴더의 `.env`(커밋 제외)와 GitHub Secrets에만 저장됩니다. GitHub에 저장하지 못했다고 나오면 `gh auth login`으로 로그인한 뒤 다시 실행합니다.

```powershell
.venv\Scripts\python -m imjr keys
```

Cloudflare를 쓰려면 계정 번호(Account ID)도 등록합니다.

```powershell
gh secret set CLOUDFLARE_ACCOUNT_ID -R Logic-Phantom/ImJR
```

## 3. 기준 사진 등록

한 번만 하면 됩니다.

```powershell
.venv\Scripts\python -m imjr refs-upload
```

## 4. 점검과 첫 실행

```powershell
gh workflow run daily.yml -R Logic-Phantom/ImJR -f mode=doctor
```

```powershell
gh workflow run daily.yml -R Logic-Phantom/ImJR -f mode=today
```

## 5. 휴대폰 알림

GitHub 앱을 설치하고 이 저장소 알림을 켜면 영상이 완성될 때 이슈 알림이 옵니다. 영상 링크는 Hugging Face에 로그인한 본인에게만 열립니다.

## 6. 틱톡 초안함 전송 (선택, 실제 동작 미확인)

[검토 문서](PROMPT_REVIEW.md#틱톡)의 조건을 먼저 읽어 주세요.

1. [TikTok for Developers](https://developers.tiktok.com/)에서 앱과 Sandbox를 만듭니다. Login Kit(Desktop)과 Content Posting API를 추가하고 권한은 `video.upload`, Redirect URI는 `http://127.0.0.1:3455/callback/`로 합니다.
2. Sandbox의 Target users에 본인 틱톡 계정을 추가합니다.
3. 토큰 암호화 키를 만들어 `.env`의 `TOKEN_STORE_KEY`에 적습니다.

```powershell
.venv\Scripts\python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

4. 틱톡에 로그인해 연결합니다.

```powershell
.venv\Scripts\python -m imjr tiktok-auth
```

5. `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TOKEN_STORE_KEY`를 GitHub Secrets에 넣고, Variables에 `TIKTOK_DELIVERY=inbox`를 추가합니다.
