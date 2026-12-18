from app.planner import build_week_plan


def test_seven_day_plan_respects_budget_and_allergy():
    result = build_week_plan(
        days=7,
        servings=2,
        budget=60,
        max_time_min=0,
        equipment=["电饭煲", "炒锅"],
        restrictions=["花生"],
        pantry_items=[],
    )
    assert "error" not in result
    assert len(result["plan"]) == 7
    assert result["dishes_per_day"] in (1, 2)
    if not result["over_budget"]:
        assert result["estimated_shopping_cost"] <= 60
    assert all("花生" not in item["name"] for item in result["shopping_list"])


def test_rice_cooker_only_plan():
    result = build_week_plan(
        days=3,
        servings=2,
        budget=60,
        max_time_min=0,
        equipment=["电饭煲"],
        restrictions=[],
        pantry_items=[],
    )
    assert "error" not in result
    assert len(result["plan"]) == 3
    for day in result["plan"]:
        for dish in day["dishes"]:
            assert set(dish.get("equipment", [])) <= {"电饭煲"}


def test_low_budget_gives_options():
    result = build_week_plan(
        days=7,
        servings=2,
        budget=10,
        max_time_min=0,
        equipment=["电饭煲"],
        restrictions=[],
        pantry_items=[],
    )
    assert "error" not in result
    assert result["over_budget"] or result["dishes_per_day"] == 1
    assert result.get("options")
