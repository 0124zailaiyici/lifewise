import json
import math
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
RECIPES = json.loads((DATA_DIR / "recipes.json").read_text(encoding="utf-8"))
PRICES = json.loads((DATA_DIR / "prices.json").read_text(encoding="utf-8"))
FREE_ITEMS = {"水"}
MAIN_ROLES = {"main", "staple"}
VEG_ROLES = {"veg", "soup"}
PROTEIN_HINTS = ("鸡蛋", "肉", "鱼", "虾", "豆腐", "牛奶", "牛肉", "鸡胸")


def _role(recipe: dict) -> str:
    return recipe.get("role", "main")


def _has_protein(recipe: dict) -> bool:
    if _role(recipe) == "main":
        return True
    return any(
        any(hint in item.get("name", "") for hint in PROTEIN_HINTS)
        for item in recipe.get("ingredients", [])
    )


def _pantry_map(items: list[dict]) -> dict[tuple[str, str], float]:
    result = {}
    for item in items:
        name = item.get("name")
        unit = item.get("unit") or ""
        if name:
            result[(name, unit)] = float(item.get("quantity") or 0)
    return result


def _filter_recipes(restrictions: list[str], equipment: list[str], max_time_min: int) -> list[dict]:
    result = []
    for recipe in RECIPES:
        ingredient_names = [item["name"] for item in recipe["ingredients"]]
        tags = recipe.get("tags", [])
        if restrictions and any(
            restriction in text
            for restriction in restrictions
            for text in ingredient_names + tags
        ):
            continue
        if equipment and not set(recipe.get("equipment", [])).issubset(set(equipment)):
            continue
        if max_time_min and recipe["time_min"] > max_time_min:
            continue
        result.append(recipe)
    return result


def _scale_ingredients(recipe: dict, servings: int) -> list[dict]:
    scale = servings / max(recipe.get("servings", 2), 1)
    return [
        {
            "name": item["name"],
            "quantity": item["quantity"] * scale,
            "unit": item["unit"],
        }
        for item in recipe["ingredients"]
    ]


def _cost_of_ingredients(ingredients: list[dict]) -> tuple[float, list[str]]:
    total = 0.0
    unknown = []
    for item in ingredients:
        if item["name"] in FREE_ITEMS:
            continue
        info = PRICES.get(item["name"])
        if not info:
            unknown.append(item["name"])
            continue
        total += item["quantity"] * info["price"]
    return round(total, 2), unknown


def _recipe_cost(recipe: dict, servings: int) -> tuple[float, list[str]]:
    return _cost_of_ingredients(_scale_ingredients(recipe, servings))


def _score(recipe: dict, pantry: dict, servings: int, cheap: bool):
    ingredients = _scale_ingredients(recipe, servings)
    hits = sum(1 for item in ingredients if (item["name"], item["unit"]) in pantry)
    cost, _ = _cost_of_ingredients(ingredients)
    if cheap:
        return (cost, -hits, recipe["time_min"], recipe["name"])
    return (-hits, cost, recipe["time_min"], recipe["name"])


def _cycle(ordered: list[dict], days: int) -> list[dict]:
    plan = []
    cursor = 0
    while len(plan) < days:
        recipe = ordered[cursor % len(ordered)]
        if plan and recipe["name"] == plan[-1]["name"] and len(ordered) > 1:
            for offset in range(1, len(ordered)):
                candidate = ordered[(cursor + offset) % len(ordered)]
                if candidate["name"] != plan[-1]["name"]:
                    recipe = candidate
                    cursor += offset
                    break
        plan.append(recipe)
        cursor += 1
    return plan


def _fill_days(
    pool: list[dict],
    days: int,
    pantry: dict,
    servings: int,
    cheap: bool,
    dishes_per_day: int,
) -> tuple[list[list[dict]], int]:
    mains = [recipe for recipe in pool if _role(recipe) in MAIN_ROLES]
    vegetables = [recipe for recipe in pool if _role(recipe) in VEG_ROLES]
    protein_pool = [recipe for recipe in pool if _has_protein(recipe)]
    main_pool = protein_pool if protein_pool else mains

    if dishes_per_day >= 2 and main_pool and vegetables:
        main_order = sorted(main_pool, key=lambda recipe: _score(recipe, pantry, servings, cheap))
        veg_order = sorted(vegetables, key=lambda recipe: _score(recipe, pantry, servings, cheap))
        plan = []
        for index in range(days):
            main = main_order[index % len(main_order)]
            veg = veg_order[index % len(veg_order)]
            if plan and main["name"] == plan[-1][0]["name"] and len(main_order) > 1:
                main = main_order[(index + 1) % len(main_order)]
            if plan and veg["name"] == plan[-1][1]["name"] and len(veg_order) > 1:
                veg = veg_order[(index + 1) % len(veg_order)]
            plan.append([main, veg])
        return plan, 2

    # 菜谱池不够或用户只要一道菜：优先带蛋白质的菜，避免只有主食/素菜
    base = protein_pool if protein_pool else (mains if mains else pool)
    ordered = sorted(base, key=lambda recipe: _score(recipe, pantry, servings, cheap))
    return [[recipe] for recipe in _cycle(ordered, days)], 1


def _aggregate(plan_days: list[list[dict]], servings: int) -> dict[tuple[str, str], float]:
    required: dict[tuple[str, str], float] = {}
    for day in plan_days:
        for recipe in day:
            for item in _scale_ingredients(recipe, servings):
                key = (item["name"], item["unit"])
                required[key] = required.get(key, 0) + item["quantity"]
    return required


def _shopping_list(required: dict, pantry: dict):
    shopping = []
    already_enough = []
    for (name, unit), needed in required.items():
        if name in FREE_ITEMS:
            continue
        have = pantry.get((name, unit), 0)
        if needed - have > 1e-6:
            shopping.append(
                {"name": name, "quantity": round(needed - have, 2), "unit": unit}
            )
        else:
            already_enough.append(
                {"name": name, "need": round(needed, 2), "have": have, "unit": unit}
            )
    return shopping, already_enough


def _verify(
    days: int,
    plan_days: list[list[dict]],
    restrictions: list[str],
    equipment: list[str],
    max_time_min: int,
    budget: float | None,
    shopping_cost: float,
    has_main: bool,
    has_protein: bool,
) -> list[str]:
    violations = []
    if len(plan_days) != days:
        violations.append(f"菜单天数不对：需要 {days} 天，实际 {len(plan_days)} 天")

    for day in plan_days:
        if has_main and not any(_role(recipe) in MAIN_ROLES for recipe in day):
            violations.append("有一天缺少主食或蛋白质")
        if has_protein and not any(_has_protein(recipe) for recipe in day):
            violations.append("有一天缺少明确的蛋白质来源")
        for recipe in day:
            ingredient_names = [item["name"] for item in recipe["ingredients"]]
            tags = recipe.get("tags", [])
            if restrictions and any(
                restriction in text
                for restriction in restrictions
                for text in ingredient_names + tags
            ):
                violations.append(f"{recipe['name']} 含忌口食材")
            if equipment and not set(recipe.get("equipment", [])).issubset(set(equipment)):
                violations.append(f"{recipe['name']} 需要额外厨具：{recipe.get('equipment', [])}")
            if max_time_min and recipe["time_min"] > max_time_min:
                violations.append(f"{recipe['name']} 用时 {recipe['time_min']} 分钟，超过限制")

    if budget is not None and shopping_cost > budget:
        violations.append(f"预计采购 {shopping_cost} 元，超过预算 {budget} 元")
    return violations


def _build_plan_output(plan_days: list[list[dict]], servings: int) -> list[dict]:
    output = []
    for index, day in enumerate(plan_days):
        dishes = []
        for recipe in day:
            dishes.append(
                {
                    "recipe": recipe["name"],
                    "role": _role(recipe),
                    "time_min": recipe["time_min"],
                    "equipment": recipe.get("equipment", []),
                    "recipe_cost": _recipe_cost(recipe, servings)[0],
                }
            )
        output.append(
            {
                "day": index + 1,
                "dishes": dishes,
                "time_min": sum(dish["time_min"] for dish in dishes),
                "equipment": sorted(
                    {item for recipe in day for item in recipe.get("equipment", [])}
                ),
            }
        )
    return output


def build_week_plan(
    days: int,
    servings: int,
    budget: float | None,
    max_time_min: int,
    equipment: list[str],
    restrictions: list[str],
    pantry_items: list[dict],
    dishes_per_day: int = 2,
) -> dict:
    days = max(1, min(days, 7))
    servings = max(1, servings)
    requested = max(1, min(dishes_per_day, 2))
    pantry = _pantry_map(pantry_items)

    pool = _filter_recipes(restrictions, equipment, max_time_min)
    if not pool:
        return {
            "error": "没有符合条件（忌口/厨具/时间）的菜谱",
            "next_step": "放宽厨具或时间条件，或补充菜谱库",
            "equipment": equipment,
            "restrictions": restrictions,
        }

    has_main = any(_role(recipe) in MAIN_ROLES for recipe in pool)
    has_protein = any(_has_protein(recipe) for recipe in pool)
    attempt_specs = [(requested, False), (requested, True)]
    if requested > 1:
        attempt_specs.append((1, True))

    attempts = []
    best = None
    for attempt, (dishes_target, cheap) in enumerate(attempt_specs, start=1):
        plan_days, actual_dishes = _fill_days(
            pool, days, pantry, servings, cheap, dishes_target
        )
        required = _aggregate(plan_days, servings)
        shopping, already_enough = _shopping_list(required, pantry)
        shopping_cost, _ = _cost_of_ingredients(shopping)
        violations = _verify(
            days, plan_days, restrictions, equipment, max_time_min,
            budget, shopping_cost, has_main, has_protein,
        )
        plan_output = _build_plan_output(plan_days, servings)
        attempts.append(
            {
                "attempt": attempt,
                "strategy": "经济优先" if cheap else "库存优先",
                "dishes_per_day": actual_dishes,
                "shopping_cost": shopping_cost,
                "violations": violations,
            }
        )
        best = {
            "days": days,
            "servings": servings,
            "requested_dishes_per_day": requested,
            "dishes_per_day": actual_dishes,
            "plan": plan_output,
            "shopping_list": shopping,
            "already_enough": already_enough,
            "estimated_shopping_cost": shopping_cost,
            "budget": budget,
            "over_budget": budget is not None and shopping_cost > budget,
            "attempts": attempts,
            "notes": [],
        }
        if not violations:
            break

    names = [dish["recipe"] for day in best["plan"] for dish in day["dishes"]]
    if len(set(names)) < len(names):
        best["notes"].append(
            f"符合条件的菜谱不足以每天完全不重复，菜单里出现了重复（共 {len(set(names))} 道不同菜）"
        )
    if best["dishes_per_day"] < requested:
        best["notes"].append(
            f"菜谱池或预算限制，已从一天 {requested} 道退回一天 {best['dishes_per_day']} 道"
        )

    light_days = [
        day["day"]
        for day in best["plan"]
        if len(day["dishes"]) == 1 and day["dishes"][0]["role"] in VEG_ROLES
    ]
    if light_days:
        best["notes"].append(
            f"第 {'、'.join(str(day) for day in light_days)} 天只有素菜，建议再配一道主食或蛋白质"
        )

    if best["over_budget"]:
        best["notes"].append(
            f"经济优先重排后仍需 {best['estimated_shopping_cost']} 元，超出预算 {budget} 元"
        )
        options = [
            f"把预算提高到 {math.ceil(best['estimated_shopping_cost'])} 元",
            "接受重复菜谱，优先买便宜的食材",
        ]
        shorter_days = max(1, days - 2)
        if shorter_days < days:
            chosen_short, _ = _fill_days(
                pool, shorter_days, pantry, servings, True, best["dishes_per_day"]
            )
            required_short = _aggregate(chosen_short, servings)
            shopping_short, _ = _shopping_list(required_short, pantry)
            short_cost, _ = _cost_of_ingredients(shopping_short)
            if short_cost <= budget:
                options.append(
                    f"把天数减少到 {shorter_days} 天，采购约 {short_cost} 元，在预算内"
                )
            else:
                options.append(
                    f"把天数减少到 {shorter_days} 天，仍需约 {short_cost} 元"
                )
        best["options"] = options

    best["notes"].append("价格是内置参考价，不是实时报价；未知食材没有计入总价")
    return best
