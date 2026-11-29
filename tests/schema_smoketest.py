"""Smoke test for the flat LLM schema: union-free JSON schema + lossless round trip.

Flattens every scene of episodes/sample-pilot/episode.json into LLMSceneDraft,
converts back with draft_to_episode(), and checks each visual matches.

Usage:  .venv/bin/python tests/schema_smoketest.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
from anthropic import transform_schema  # noqa: E402
from schemas import Episode, LLMEpisodeDraft, LLMSceneDraft, draft_to_episode  # noqa: E402

EMPTY = dict(kicker="", title="", headline="", subtitle="", source="", unit_prefix="", unit_suffix="",
             points=[], highlight_index=-1, callout_text="", items=[], metric_value=0, decimals=0,
             context_line="", search_query="", fallback_query="", stat_badge="")


def flatten(scene: dict) -> dict:
    v = scene["visual"]; t = v["template"]; f = dict(EMPTY)
    if t == "title_card":
        f.update(kicker=v["kicker"], title=v["headline"], subtitle=v["subtitle"], source=v["source_label"])
    elif t == "line_chart":
        f.update(title=v["title"], subtitle=v["subtitle"], unit_prefix=v["unit_prefix"], unit_suffix=v["unit_suffix"],
                 points=v["points"], highlight_index=-1 if v["highlight_index"] is None else v["highlight_index"],
                 callout_text=v["callout_text"] or "", source=v["source"])
    elif t == "bar_comparison":
        f.update(title=v["title"], subtitle=v["subtitle"], unit_prefix=v["unit_prefix"], unit_suffix=v["unit_suffix"],
                 items=v["items"], source=v["source"])
    elif t == "metric_callout":
        f.update(title=v["title"], metric_value=v["metric_value"], unit_prefix=v["prefix"], unit_suffix=v["suffix"],
                 decimals=v["decimals"], context_line=v["context_line"], source=v["source"])
    else:
        fm = v["fallback_metric"]
        f.update(kicker=v["kicker"], headline=v["headline"], stat_badge=v["stat_badge"] or "",
                 search_query=v["search_query"], fallback_query=v["fallback_query"], source=v["source_label"],
                 title=fm["title"], metric_value=fm["metric_value"], unit_prefix=fm["prefix"], unit_suffix=fm["suffix"],
                 decimals=fm["decimals"], context_line=fm["context_line"])
    return {"id": scene["id"], "narration_text": scene["narration_text"], "template": t, **f}


def main() -> int:
    schema = json.dumps(transform_schema(LLMEpisodeDraft))
    assert "anyOf" not in schema and "oneOf" not in schema, "LLM schema must be union-free"
    print(f"LLM schema: {len(schema)} chars, no anyOf/oneOf")

    sample = json.loads((ROOT / "episodes/sample-pilot/episode.json").read_text(encoding="utf-8"))
    draft = LLMEpisodeDraft(
        episode_title=sample["episode_title"], slug="ignored", theme="light",
        shorts_start_index=sample["shorts_scene_range"][0], shorts_end_index=sample["shorts_scene_range"][1],
        scenes=[LLMSceneDraft(**flatten(s)) for s in sample["scenes"]],
        claims_to_verify=["example claim (source)"],
    )
    ep = draft_to_episode(draft, slug="sample-pilot")
    Episode.model_validate(ep.model_dump())  # re-validate the render contract
    orig = Episode.model_validate(sample)
    for a, b in zip(orig.scenes, ep.scenes):
        assert a.visual.model_dump() == b.visual.model_dump(), (a.id, a.visual, b.visual)
        print(f"  {b.id}: {b.visual.template:15} round-trips OK ({b.duration_in_frames} est. frames)")
    assert ep.shorts_scene_range == orig.shorts_scene_range

    # Edge cases: out-of-range highlight, empty optional strings, missing fallback_query.
    weird = LLMSceneDraft(**{**flatten(sample["scenes"][1]), "highlight_index": 99, "callout_text": "  "})
    br = LLMSceneDraft(**{**flatten(sample["scenes"][-1]), "fallback_query": "", "stat_badge": "", "source": "UNCTAD"})
    ep2 = draft_to_episode(LLMEpisodeDraft(episode_title="t", slug="s", theme="dark", shorts_start_index=5,
                                           shorts_end_index=2, scenes=[weird, br], claims_to_verify=[]))
    lc, bo = ep2.scenes[0].visual, ep2.scenes[1].visual
    assert lc.highlight_index is None and lc.callout_text is None
    assert bo.stat_badge is None and bo.fallback_query and bo.source_label == "Source: UNCTAD"
    assert ep2.shorts_scene_range == (1, 1) and ep2.theme == "dark"
    print("Edge cases OK. ALL SCHEMA CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
