"""키 등록. 사용자가 직접 실행해 숨김 입력창에 붙여 넣는다. 값은 화면에 찍지 않고 .env(커밋 제외)와 GitHub Secrets에만 저장한다."""
from __future__ import annotations
import getpass, re, subprocess
import httpx
from .core import ROOT, Blocked, cfg, env


def _works(name: str, value: str) -> bool | None:
    """연결만 확인한다 (생성 쿼터를 쓰지 않는다). None = 확인하지 못함."""
    url, headers = {"HF_TOKEN": ("https://huggingface.co/api/whoami-v2", {"Authorization": f"Bearer {value}"}),
                    "GEMINI_API_KEY": ("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1", {"x-goog-api-key": value}),
                    "CLOUDFLARE_API_TOKEN": ("https://api.cloudflare.com/client/v4/user/tokens/verify", {"Authorization": f"Bearer {value}"})}[name]
    try:
        code = httpx.get(url, headers=headers, timeout=20).status_code
    except httpx.HTTPError:
        return None
    return True if code == 200 else False if code in (400, 401, 403) else None


def write_env(name: str, value: str) -> None:
    p = ROOT / ".env"
    text = p.read_text(encoding="utf8") if p.exists() else (ROOT / ".env.example").read_text(encoding="utf8")
    line = f"{name}={value}"
    text = re.sub(rf"(?m)^{name}=.*$", lambda _: line, text) if re.search(rf"(?m)^{name}=", text) else text.rstrip("\n") + f"\n{line}\n"
    p.write_text(text, encoding="utf8", newline="\n")


def save(name: str, value: str) -> None:
    write_env(name, value)
    r = subprocess.run(["gh", "secret", "set", name, "-R", cfg()["delivery"]["github_repo"]], input=value, text=True, capture_output=True)
    if r.returncode:
        raise Blocked(f"GitHub Secrets 등록 실패: {name}", "secret_not_saved")


def setup() -> int:
    print("값을 붙여 넣고 Enter를 누르세요. 보안을 위해 화면에는 아무것도 보이지 않습니다. 건너뛰려면 그냥 Enter.\n")
    bad = 0
    for name, label in (("HF_TOKEN", "1/3 Hugging Face 토큰 (hf_ 로 시작)"), ("GEMINI_API_KEY", "2/3 Gemini API 키"), ("CLOUDFLARE_API_TOKEN", "3/3 Cloudflare API 토큰")):
        value = re.sub(r"[\x00-\x20\x7f\"']", "", getpass.getpass(f"{label}: "))
        if not value:
            print("   건너뜀" + (" (이미 등록된 값 유지)" if env(name) else ""))
            continue
        ok = _works(name, value)
        if ok is False:
            bad += 1
            print(f"   {len(value)}글자를 받았지만 서비스가 거절했습니다. 저장하지 않았습니다. 값을 다시 복사해 주세요.")
            continue
        save(name, value)
        print("   저장했습니다." + ("" if ok else " (연결 확인은 하지 못했습니다)"))
    print("\n끝났습니다." if not bad else f"\n{bad}개가 거절됐습니다. 같은 명령을 다시 실행하면 됩니다.")
    return 1 if bad else 0
