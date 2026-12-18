package com.lifewise.controller;

import com.lifewise.common.ApiResponse;
import com.lifewise.entity.MealPlan;
import com.lifewise.service.MealPlanService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/agent/meal-plans")
@RequiredArgsConstructor
public class AgentMealPlanController {

    private final MealPlanService mealPlanService;

    @GetMapping
    public ApiResponse<List<MealPlan>> list(@RequestAttribute("userId") Long userId) {
        return ApiResponse.success(mealPlanService.list(userId));
    }
}
