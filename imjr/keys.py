"""키 등록. 사용자가 키를 복사하고 창의 버튼을 누른다. 값은 화면에 찍지 않고 .env(커밋 제외)와 GitHub Secrets에만 저장한다."""
from __future__ import annotations
import getpass, re, subprocess, time
import httpx
from .core import ROOT, Blocked, cfg, env

KEYS = (("HF_TOKEN", "Hugging Face 토큰", "화면에 나온 hf_ 로 시작하는 값", r"hf_[A-Za-z0-9]{20,}"),
        ("GEMINI_API_KEY", "Gemini API 키", "Google AI Studio에서 '경고' 표시가 없는 키", r"(AIza|AQ\.)[\w.-]{20,}"),
        ("CLOUDFLARE_API_TOKEN", "Cloudflare API 토큰", "화면에 나온 토큰 값", r"[\w-]{40,}"),
        ("BUFFER_API_KEY", "Buffer API 키", "Buffer 설정의 API 화면에서 만든 키 (틱톡 자동 게시용)", r"(?!hf_|AIza|AQ\.|cfut_)[\w.-]{20,}"))


def _works(name: str, value: str) -> bool | None:
    """연결만 확인한다 (생성 쿼터를 쓰지 않는다). None = 확인하지 못함."""
    url, headers = {"HF_TOKEN": ("https://huggingface.co/api/whoami-v2", {"Authorization": f"Bearer {value}"}),
                    "GEMINI_API_KEY": ("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1", {"x-goog-api-key": value}),
                    "CLOUDFLARE_API_TOKEN": ("https://api.cloudflare.com/client/v4/user/tokens/verify", {"Authorization": f"Bearer {value}"}),
                    "BUFFER_API_KEY": ("https://api.buffer.com", {"Authorization": f"Bearer {value}"})}[name]
    try:
        if name == "BUFFER_API_KEY":
            r = httpx.post(url, headers=headers, json={"query": "query { account { id } }"}, timeout=20)
            return None if r.status_code >= 500 or r.status_code == 429 else r.status_code == 200 and not r.json().get("errors")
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
    why = ""
    for wait in (0, 2, 5):   # 잠깐의 연결 실패로 멈추지 않게 세 번까지 시도한다
        time.sleep(wait)
        try:
            r = subprocess.run(["gh", "secret", "set", name, "-R", cfg()["delivery"]["github_repo"]], input=value, text=True, encoding="utf8", errors="replace", capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as e:
            why = type(e).__name__
            continue
        if r.returncode == 0:
            return
        why = " ".join(r.stderr.replace(value, "***").split())[:160]
    raise Blocked(f"이 PC에는 저장했지만 GitHub에는 저장하지 못했습니다. ({why})", "secret_not_saved")


def on_github() -> set[str]:
    """GitHub Secrets에 등록된 이름. 값은 GitHub에서도 다시 읽을 수 없다."""
    try:
        r = subprocess.run(["gh", "secret", "list", "-R", cfg()["delivery"]["github_repo"]], text=True, encoding="utf8", errors="replace", capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {line.split("\t")[0] for line in r.stdout.splitlines()} if r.returncode == 0 else set()


def accept(name: str, raw: str) -> tuple[bool, str]:
    """형식이 맞는 값만 해당 서비스에 확인하고 저장한다. 엉뚱한 클립보드 내용은 밖으로 보내지 않는다."""
    value = re.sub(r"[\x00-\x20\x7f\"']", "", raw)
    pattern = next(k[3] for k in KEYS if k[0] == name)
    if not value:
        return False, "복사된 값이 없습니다. 크롬에서 먼저 복사해 주세요."
    if not re.fullmatch(pattern, value, re.ASCII):
        return False, "이 칸에 맞는 값이 아닙니다. 다시 복사해 주세요."
    ok = _works(name, value)
    if ok is False:
        return False, "서비스가 거절했습니다. 값을 다시 복사해 주세요."
    try:
        save(name, value)
    except Blocked as e:
        return False, str(e)
    return True, "저장했습니다." + ("" if ok else " (연결 확인은 하지 못했습니다)")


def setup() -> int:
    """창을 띄울 수 없을 때 쓰는 터미널 입력."""
    print("값을 붙여 넣고 Enter를 누르세요. 화면에는 보이지 않습니다. 건너뛰려면 그냥 Enter.\n")
    bad = 0
    for name, label, _, _ in KEYS:
        raw = getpass.getpass(f"{label}: ")
        if not raw.strip():
            print("   건너뜀" + (" (이미 등록된 값 유지)" if env(name) else ""))
            continue
        ok, msg = accept(name, raw)
        bad += not ok
        print("   " + msg)
    return 1 if bad else 0


def window() -> int:
    import ctypes
    import tkinter as tk
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    root = tk.Tk()
    root.title("조랭이 키 등록")
    root.attributes("-topmost", True)
    font, there = "Malgun Gothic", on_github()
    done = {k[0] for k in KEYS if env(k[0]) and k[0] in there}
    half = {k[0] for k in KEYS if env(k[0])} - done   # 이 PC에는 있고 GitHub에는 없는 키: 다시 복사하지 않아도 된다
    box = tk.Frame(root, padx=24, pady=18)
    box.pack()
    tk.Label(box, text="크롬에서 복사한 뒤, 같은 줄의 버튼을 누르세요", font=(font, 13, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

    def press(name: str, status: tk.Label) -> None:
        status.config(text="확인하는 중입니다...", fg="#555555")
        root.update()
        try:
            raw = env(name) if name in half else root.clipboard_get()
        except tk.TclError:
            raw = ""
        ok, msg = accept(name, raw)
        status.config(text=msg, fg="#1a7f37" if ok else "#c62828")
        print(f"{name}: {msg}", flush=True)
        if ok:
            done.add(name)
        if len(done) == len(KEYS):
            foot.config(text="모두 저장했습니다. 이 창은 곧 닫힙니다.", fg="#1a7f37")
            root.after(3000, root.destroy)

    for i, (name, label, where, _) in enumerate(KEYS):
        cell = tk.Frame(box)
        cell.grid(row=i + 1, column=0, sticky="w", pady=8, padx=(0, 24))
        tk.Label(cell, text=f"{i + 1}. {label}", font=(font, 11, "bold")).pack(anchor="w")
        tk.Label(cell, text=where, font=(font, 9), fg="#555555").pack(anchor="w")
        state = "이미 저장되어 있습니다." if name in done else "이 PC에는 저장됐습니다. 복사 없이 버튼만 누르세요." if name in half else "아직 저장하지 않았습니다."
        status = tk.Label(cell, text=state, font=(font, 9), fg="#1a7f37" if name in done else "#555555", width=48, anchor="w")
        status.pack(anchor="w")
        tk.Button(box, text="GitHub에 저장" if name in half else "복사한 값 저장", width=13, font=(font, 11), padx=12, pady=6, command=lambda n=name, s=status: press(n, s)).grid(row=i + 1, column=1)
    foot = tk.Label(box, text="키는 화면에 보이지 않고, 이 PC의 .env와 GitHub Secrets에만 저장됩니다.", font=(font, 9), fg="#555555")
    foot.grid(row=9, column=0, columnspan=2, sticky="w", pady=(10, 0))
    root.mainloop()
    missing = [k[1] for k in KEYS if k[0] not in done]
    print("남은 키: " + ", ".join(missing) if missing else "세 가지 키를 모두 저장했습니다.")
    return 1 if missing else 0


def run() -> int:
    try:
        import tkinter as tk
    except ImportError:
        return setup()
    try:
        return window()
    except tk.TclError:
        return setup()
