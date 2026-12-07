import json
from pathlib import Path

import pytest

from ai_answerme.application.answering import (
    QuestionAnswerer,
    RoutedAnswerer,
    build_routed_answerer,
)
from ai_answerme.evaluation.generation_eval import run_generation_eval, write_report
from ai_answerme.generation.routing import QuestionRouter, RouteDecision, RoutingConfigError
from tests.unit.test_generation import (
    CONFIG,
    FakeGenerator,
    FakeRetriever,
    _chunk,
    _dataset,
    _record,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ROUTE_CONFIG = json.loads(
    (PROJECT_ROOT / "configs/experiments/route-0.1.json").read_text(encoding="utf-8")
)

RULES = [
    {"route": "worked", "name": "calculate", "pattern": r"\bcalculat\w*"},
    {"route": "worked", "name": "draw", "pattern": r"\bdraw\b"},
]


def _router():
    return QuestionRouter("fast", RULES, {"fast", "worked"})


# --- router ------------------------------------------------------------------------------


def test_first_matching_rule_wins_case_insensitive():
    assert _router().route("CALCULATE and draw the result") == RouteDecision("worked", "calculate")
    assert _router().route("Draw the diagram.") == RouteDecision("worked", "draw")


def test_no_match_uses_default_route():
    assert _router().route("Explain the role of the kernel.") == RouteDecision("fast", None)


@pytest.mark.parametrize(
    "default, rules",
    [
        ("slow", RULES),  # default is not a route
        ("fast", [{"route": "nowhere", "name": "x", "pattern": "x"}]),  # unknown route
        ("fast", [{"route": "worked", "name": "x", "pattern": "("}]),  # bad regex
    ],
)
def test_bad_routing_config_is_refused(default, rules):
    with pytest.raises(RoutingConfigError):
        QuestionRouter(default, rules, {"fast", "worked"})


# Synthetic questions (not exam text): the route-0.1 rules on typical phrasings.
@pytest.mark.parametrize(
    "question, route",
    [
        ("Calculate the average waiting time of the processes.", "worked"),
        ("Determine the broadcast address of the subnet.", "worked"),
        ("What are the completion times of P1 and P2?", "worked"),
        ("Draw the Gantt chart for round robin scheduling.", "worked"),
        ("Create a sequence diagram for the login process.", "worked"),
        ("Show the commands to configure RIP on router R1.", "worked"),
        ("Write the pseudocode for the producer and the consumer.", "worked"),
        ("Apply the LRU policy to the reference string.", "worked"),
        ("Explain the difference between a process and a thread.", "fast"),
        ("List THREE (3) types of system requirements.", "fast"),
        ("Discuss TWO (2) benefits of a sequence diagram.", "fast"),
        ("Briefly explain why the TLB improves performance.", "fast"),
        ("What is the purpose of a subnet mask?", "fast"),
    ],
)
def test_route_0_1_rules_on_typical_phrasings(question, route):
    assert QuestionRouter.from_config(ROUTE_CONFIG["routing"]).route(question).route == route


# --- routed answerer ---------------------------------------------------------------------


def _routed():
    retriever = FakeRetriever([_chunk(1)])
    fast = QuestionAnswerer(retriever, FakeGenerator("fast [S1]"), CONFIG, {})
    worked = QuestionAnswerer(
        retriever, FakeGenerator("worked [S1]"), {**CONFIG, "config_version": "gen-w"}, {}
    )
    return RoutedAnswerer(_router(), {"fast": fast, "worked": worked})


def test_routed_answerer_uses_the_chosen_route_and_records_it():
    answer = _routed().answer("Calculate the size.")
    assert (answer.text, answer.route, answer.route_rule) == ("worked [S1]", "worked", "calculate")
    assert answer.config_version == "gen-w"
    answer = _routed().answer("Explain paging.")
    assert (answer.text, answer.route, answer.route_rule) == ("fast [S1]", "fast", None)


def test_routing_ignores_earlier_parts_shown_to_the_model():
    question = "Earlier parts of this question:\n(a) Calculate X.\nExplain why X matters."
    answer = _routed().answer(question, retrieval_query="Explain why X matters.")
    assert answer.route == "fast"


def test_generation_eval_reports_routes(tmp_path):
    records = [
        {**_record("R1"), "question": {"text": "Calculate X.", "parent_context": None, "marks": 2}},
        _record("R2"),
    ]
    config = {**CONFIG, **{k: ROUTE_CONFIG[k] for k in ("config_version", "routing")}}
    result = run_generation_eval(config, _routed(), _dataset(tmp_path, records))
    assert [r["route"] for r in result["per_record"]] == ["worked", "fast"]
    routes = result["summary"]["routes"]
    assert routes["worked"]["records"] == 1 and routes["fast"]["records"] == 1
    text = write_report(result, tmp_path / "reports").read_text(encoding="utf-8")
    assert "route worked (calculate)" in text and "| Routes |" in text


def test_routes_must_share_one_retrieval_config(tmp_path):
    for name, retrieval in (("a", "configs/r1.json"), ("b", "configs/r2.json")):
        (tmp_path / f"{name}.json").write_text(
            json.dumps({**CONFIG, "retrieval_config": retrieval}), encoding="utf-8"
        )
    config = {"routing": {"default": "a", "routes": {"a": "a.json", "b": "b.json"}, "rules": []}}
    with pytest.raises(RoutingConfigError, match="share one retrieval config"):
        build_routed_answerer(config, tmp_path, [])


def test_route_0_1_names_existing_configs_with_one_retrieval_config():
    routes = ROUTE_CONFIG["routing"]["routes"]
    configs = [json.loads((PROJECT_ROOT / p).read_text(encoding="utf-8")) for p in routes.values()]
    assert len({c["retrieval_config"] for c in configs}) == 1
