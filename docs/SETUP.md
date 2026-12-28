# 처음 설정

비밀 값은 채팅이나 파일에 적지 말고 아래 명령의 입력 창에 직접 붙여 넣습니다.

## 1. Hugging Face (필수)

1. [새 데이터셋](https://huggingface.co/new-dataset)에서 이름 `imjr-assets`, **Private**으로 만듭니다.
2. [토큰 만들기](https://huggingface.co/settings/tokens/new?tokenType=fineGrained)에서 Fine-grained 토큰을 만듭니다. 권한은 `imjr-assets` 데이터셋의 읽기와 쓰기만 켭니다.
3. 등록합니다.

```powershell
gh secret set HF_TOKEN -R Logic-Phantom/ImJR
```

4. 같은 토큰을 이 폴더의 `.env`에 `HF_TOKEN=` 뒤에 적고 기준 사진을 올립니다. 한 번만 하면 됩니다.

```powershell
.venv\Scripts\python -m imjr refs-upload
```

## 2. Gemini (권장)

없으면 자동 심사를 못 해서 모든 영상이 '검수 보류'로 옵니다. [Google AI Studio](https://aistudio.google.com/apikey)의 키를 씁니다. 결제를 연결하지 않은 프로젝트의 키여야 무료 등급입니다.

```powershell
gh secret set GEMINI_API_KEY -R Logic-Phantom/ImJR
```

## 3. Cloudflare (권장)

있으면 요리 영상이 3장면이 되고 키프레임 후보를 2장까지 만듭니다. 없으면 한 장면으로 만듭니다. 토큰 권한은 Workers AI 읽기와 실행이면 됩니다.

```powershell
gh secret set CLOUDFLARE_ACCOUNT_ID -R Logic-Phantom/ImJR
```

```powershell
gh secret set CLOUDFLARE_API_TOKEN -R Logic-Phantom/ImJR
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
