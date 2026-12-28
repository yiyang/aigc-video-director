"""分镜拆解、可选 LLM 与质检测试。"""

from aigc_director.domain.enums import RhythmStyle, ShotKind
from aigc_director.script.composer import StoryboardComposer, extract_keywords, split_sentences, validate_storyboard
from aigc_director.timeline.planner import plan_duration


class FakeLLM:
    def __init__(self, payload, fail=False):
        self.payload = payload
        self.fail = fail
        self.calls = 0

    def complete_json(self, system, user):
        self.calls += 1
        if self.fail:
            raise RuntimeError("network down")
        return self.payload


def test_split_sentences_and_keywords():
    assert split_sentences("第一句。第二句！第三句？") == ["第一句", "第二句", "第三句"]
    kw = extract_keywords("古镜映出沉睡百年的眼睛")
    assert kw and all(len(k) >= 2 for k in kw)


def test_deterministic_composer(story):
    plan = plan_duration(target_total_sec=20, max_segments=5)
    board = StoryboardComposer().compose(story, plan)
    assert len(board.shots) == plan.segment_count
    assert board.total_duration_sec == plan.planned_total
    assert {s.kind for s in board.shots} >= {ShotKind.ESTABLISHING, ShotKind.CLOSING}
    assert all("无文字" in s.visual_prompt for s in board.shots)
    report = validate_storyboard(board, 20, 2, True)
    assert report.passed and report.score >= 90
    # 确定性
    board2 = StoryboardComposer().compose(story, plan)
    assert board.shots[0].visual_prompt == board2.shots[0].visual_prompt


def test_llm_enhancement(story):
    plan = plan_duration(target_total_sec=20, max_segments=5)
    payload = {
        "overall_title": "LLM 标题",
        "plot_twist": "镜后的人就是她自己",
        "shots": [
            {
                "title": f"镜头{i}", "golden_hook": f"钩子{i}",
                "visual_prompt": f"画面{i}", "narration": [f"旁白{i}"],
                "keywords": ["古镜", "雨夜"], "layout": "focus",
            }
            for i in range(1, plan.segment_count + 1)
        ],
    }
    llm = FakeLLM(payload)
    board = StoryboardComposer(llm=llm).compose(story, plan)
    assert llm.calls == 1
    assert board.overall_title == "LLM 标题"
    assert all("无文字" in s.visual_prompt for s in board.shots)


def test_llm_failure_falls_back(story):
    plan = plan_duration(target_total_sec=20, max_segments=5)
    llm = FakeLLM({}, fail=True)
    board = StoryboardComposer(llm=llm).compose(story, plan)
    assert llm.calls == 1
    assert board.overall_title == story.theme


def test_quality_report_flags_bad_storyboard(story):
    board = StoryboardComposer().compose(story)
    board.shots[0].visual_prompt = "清晰可见的标语"
    board.shots[0].golden_hook = ""
    report = validate_storyboard(board, 300, 1, True)
    assert not report.passed
    codes = {i.code for i in report.issues}
    assert "TEXT_IN_FRAME" in codes and "EMPTY_HOOK" in codes and "DURATION_BAND" in codes
