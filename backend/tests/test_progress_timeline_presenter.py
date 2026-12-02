"""The timeline presenter: the use case's answer in, the frontend's JSON out."""

from datetime import date

from backend.entities.progress import DateRange, ResultCounts
from backend.entities.results import FindingCategory as Category
from backend.interface_adapters.presenters.progress import (
    present_timeline,
    present_topics,
)
from backend.use_cases.progress import (
    AssessedDay,
    CategoryComparison,
    CriterionResult,
    ProgressOutput,
    ProgressPoint,
    ProgressWindow,
    TopicOption,
)

TOPIC = TopicOption(7, "Billing", "synthetic-progress")
DAY_1 = date(2026, 11, 3)
DAY_2 = date(2026, 11, 4)


def criteria(counts=None):
    counts = counts or {}
    return tuple(
        CriterionResult(category, counts.get(category, ResultCounts(0, 0, 0)))
        for category in Category
    )


def point(day, calls, counts=None):
    results = criteria(counts)
    overall = sum((item.counts for item in results), ResultCounts(0, 0, 0))
    return ProgressPoint(day, day, calls, results, overall)


def output(points, comparisons=None):
    if comparisons is None:
        comparisons = tuple(
            CategoryComparison(category, None, None) for category in Category
        )
    return ProgressOutput(
        "agent-a",
        "Agent A",
        TOPIC,
        ProgressWindow(
            DateRange(points[0].start, points[-1].end),
            sum(item.call_count for item in points),
            tuple(points),
        ),
        comparisons,
    )


def test_the_response_matches_the_frontend_contract():
    body = present_timeline(
        output([point(DAY_1, 1, {Category.PROCEDURE: ResultCounts(1, 1, 0)})])
    ).model_dump(mode="json")
    assert body.keys() == {
        "agentId",
        "agentName",
        "topic",
        "period",
        "dateBasis",
        "window",
        "comparisons",
    }
    assert body["topic"] == {
        "id": 7,
        "name": "Billing",
        "sourceDataset": "synthetic-progress",
    }
    assert (body["period"], body["dateBasis"]) == ("day", "synthetic")
    assert body["window"]["from"] == body["window"]["to"] == "2026-11-03"
    [day] = body["window"]["points"]
    assert day.keys() == {
        "start",
        "end",
        "callCount",
        "hasResults",
        "overall",
        "criteria",
    }
    assert day["criteria"][0] == {
        "id": "procedure",
        "title": day["criteria"][0]["title"],
        "counts": {"meetsCriteria": 1, "needsReview": 1, "cannotAssess": 0},
        "assessed": 2,
        "passRate": 0.5,
    }
    assert [item["id"] for item in body["comparisons"]] == [
        item["id"] for item in day["criteria"]
    ]


def test_a_zero_rate_stays_zero_and_no_assessed_findings_is_null():
    body = present_timeline(
        output(
            [
                point(
                    DAY_1,
                    2,
                    {
                        Category.PROCEDURE: ResultCounts(0, 3, 0),
                        Category.COMMUNICATION: ResultCounts(0, 0, 2),
                    },
                )
            ]
        )
    ).model_dump(mode="json")
    rates = {
        item["id"]: item["passRate"] for item in body["window"]["points"][0]["criteria"]
    }
    assert rates["procedure"] == 0
    assert rates["communication-style"] is None
    assert body["window"]["points"][0]["hasResults"] is True


def test_an_empty_day_is_a_gap_not_a_poor_result():
    body = present_timeline(output([point(DAY_1, 0)])).model_dump(mode="json")
    [day] = body["window"]["points"]
    assert (day["callCount"], day["hasResults"]) == (0, False)
    assert all(item["passRate"] is None for item in day["criteria"])
    assert all(
        item["first"] is None and item["last"] is None for item in body["comparisons"]
    )
    assert all(item["passRateChangePp"] is None for item in body["comparisons"])


def test_comparisons_carry_both_endpoint_dates_and_percentage_points():
    first = AssessedDay(
        DAY_1, CriterionResult(Category.PROCEDURE, ResultCounts(0, 1, 0))
    )
    last = AssessedDay(
        DAY_2, CriterionResult(Category.PROCEDURE, ResultCounts(3, 1, 0))
    )
    single = AssessedDay(
        DAY_2, CriterionResult(Category.COMPLETENESS, ResultCounts(1, 0, 0))
    )
    comparisons = tuple(
        CategoryComparison(Category.PROCEDURE, first, last)
        if category is Category.PROCEDURE
        else CategoryComparison(Category.COMPLETENESS, single, single)
        if category is Category.COMPLETENESS
        else CategoryComparison(category, None, None)
        for category in Category
    )
    body = present_timeline(
        output([point(DAY_1, 1), point(DAY_2, 1)], comparisons)
    ).model_dump(mode="json")
    by_id = {item["id"]: item for item in body["comparisons"]}
    procedure = by_id["procedure"]
    assert procedure["first"]["date"] == "2026-11-03"
    assert procedure["last"]["date"] == "2026-11-04"
    assert procedure["first"]["result"]["passRate"] == 0
    assert procedure["last"]["result"]["passRate"] == 0.75
    assert procedure["passRateChangePp"] == 75
    completeness = by_id["completeness"]
    assert completeness["first"] == completeness["last"]
    assert completeness["passRateChangePp"] is None


def test_topics_with_the_same_name_keep_their_own_ids():
    topics = present_topics(
        [TopicOption(1, "Billing", "set-a"), TopicOption(2, "Billing", "set-b")]
    )
    assert [topic.model_dump(mode="json") for topic in topics] == [
        {"id": 1, "name": "Billing", "sourceDataset": "set-a"},
        {"id": 2, "name": "Billing", "sourceDataset": "set-b"},
    ]
