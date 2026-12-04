"""export_metrics() must return instead of deadlocking on its own lock."""

import threading

from voice_mode.statistics import ConversationStatistics


def _run_with_timeout(fn, timeout=5.0):
    result = {}

    def target():
        result["value"] = fn()

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout)
    return thread.is_alive(), result.get("value")


def test_export_metrics_does_not_deadlock():
    stats = ConversationStatistics()
    stats.add_conversation_result("hello", "hi there", timing_str="ttfa 0.5s, total 2.0s")

    hung, export = _run_with_timeout(stats.export_metrics)

    assert not hung, "export_metrics() blocked on the tracker lock it already holds"
    assert len(export["metrics"]) == 1
    assert export["statistics"]["total_interactions"] == 1
    assert export["statistics"]["avg_ttfa"] == 0.5


def test_export_metrics_on_empty_tracker():
    hung, export = _run_with_timeout(ConversationStatistics().export_metrics)

    assert not hung
    assert export["metrics"] == []
    assert export["statistics"]["total_interactions"] == 0
