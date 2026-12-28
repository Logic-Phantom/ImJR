"""Hugging Face ZeroGPU Space 공식 클라이언트(gradio_client) 호출. 사용자 토큰의 무료 쿼터만 쓴다."""
from __future__ import annotations
import concurrent.futures, shutil
from pathlib import Path
from ..core import Blocked, Deferred, env


def call(space: str, api_name: str, timeout: float, **kwargs):
    from gradio_client import Client
    from gradio_client.exceptions import AppError
    try:
        client = Client(space, token=env("HF_TOKEN"), verbose=False)
        return client.submit(api_name=api_name, **kwargs).result(timeout=timeout)
    except AppError as e:
        text = str(e)
        if "quota" in text.lower():
            raise Deferred("ZeroGPU 무료 쿼터 부족. 다음 실행에서 이어 갑니다: " + text[:160], "zerogpu_quota") from e
        raise Deferred(f"Space 오류: {text[:200]}", "space_error") from e
    except (concurrent.futures.TimeoutError, TimeoutError) as e:
        raise Deferred(f"{space} 응답 시간 초과", "space_timeout") from e
    except ValueError as e:                       # 주소·입력 규격이 바뀐 경우
        raise Blocked(f"{space} 호출 규격 오류: {str(e)[:200]}", "space_api_changed") from e
    except Exception as e:                        # 연결 끊김 등. 무한 재시도 없이 다음 실행에 맡긴다
        raise Deferred(f"{space} 연결 실패 ({type(e).__name__})", "space_unavailable") from e


def save(result, out: Path) -> Path:
    if isinstance(result, dict):
        result = result.get("video") or result.get("path") or result
    if isinstance(result, dict):
        result = result.get("path")
    if not result or not Path(result).exists():
        raise Deferred("생성 결과 파일을 받지 못했습니다", "download_failed")
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(result, out)
    return out
