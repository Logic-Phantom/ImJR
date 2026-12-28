class PixVerseManual:
    """PixVerse 웹에서 사용자가 직접 만든다. 이 저장소는 웹사이트를 조작하거나 비공식 API를 부르지 않는다.

    주의: 약관(2026-12-04 갱신)상 무료 결과물은 비상업 용도로만 쓸 수 있다.
    """
    name, mode = "pixverse_manual", "manual"

    def available(self) -> bool:
        return True

    def guide(self, job: dict, image_link: str) -> str:
        return (f"1. https://app.pixverse.ai 에서 **Image to Video** 를 엽니다.\n2. 이 이미지를 넣습니다: {image_link}\n"
                f"3. 화면의 크레딧 소모량이 남은 무료 크레딧 안인지 확인합니다.\n4. 아래 영어 프롬프트를 붙여 넣고 9:16, {job['duration']}초로 만듭니다.\n\n"
                f"```text\n{job['prompt_en']}\n```\n\nNegative prompt\n\n```text\n{job['negative_prompt']}\n```\n\n"
                f"5. 받은 MP4를 비공개 데이터셋의 `inbox/{job['id']}/source.mp4` 로 올리면 다음 실행에서 후처리와 검수를 이어 갑니다.\n\n"
                "PixVerse 무료 결과물은 약관상 비상업 용도로만 쓸 수 있습니다.")
