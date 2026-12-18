from app.multi_agent import (
    _budget_rules,
    _merge,
    _nutrition_rules,
    supervisor_review,
)


def test_nutrition_rules_flag_single_dish_and_missing_protein():
    plan = {
        "plan": [
            {"day": day, "dishes": [{"recipe": "清炒西兰花", "role": "veg"}]}
            for day in range(1, 4)
        ]
    }
    messages = [item["message"] for item in _nutrition_rules(plan)]
    assert any("一道菜" in message for message in messages)
    assert any("蛋白质" in message for message in messages)


def test_budget_rules_severity():
    over = _budget_rules(
        {"budget": 60, "estimated_shopping_cost": 75, "over_budget": True}
    )
    assert over[0]["severity"] == "high"

    near = _budget_rules(
        {"budget": 60, "estimated_shopping_cost": 55, "over_budget": False}
    )
    assert near[0]["severity"] == "low"


def test_merge_and_verdict():
    findings = [
        {"agent": "nutrition", "severity": "medium", "message": "重复问题"},
        {"agent": "nutrition", "severity": "medium", "message": "重复问题"},
    ]
    assert len(_merge(findings)) == 1
    assert supervisor_review({"findings": findings})["verdict"] == "needs_revision"
