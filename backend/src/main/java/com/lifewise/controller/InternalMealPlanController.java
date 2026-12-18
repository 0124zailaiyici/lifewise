package com.lifewise.controller;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.lifewise.common.ApiResponse;
import com.lifewise.config.AgentProperties;
import com.lifewise.dto.MealPlanSaveRequest;
import com.lifewise.entity.MealPlan;
import com.lifewise.service.MealPlanService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/internal/meal-plans")
@RequiredArgsConstructor
public class InternalMealPlanController {

    private final MealPlanService mealPlanService;
    private final AgentProperties agentProperties;
    private final ObjectMapper objectMapper;

    @PostMapping
    public ApiResponse<MealPlan> save(
            @RequestHeader(value = "X-Internal-Token", required = false) String token,
            @RequestBody MealPlanSaveRequest request) {
        if (!agentProperties.getInternalToken().equals(token)) {
            return ApiResponse.error(401, "bad internal token");
        }
        if (request.getPlanId() == null || request.getUserId() == null) {
            return ApiResponse.error(400, "planId/userId 不能为空");
        }
        try {
            String json = objectMapper.writeValueAsString(request.getPlan());
            return ApiResponse.success(
                    mealPlanService.saveIfAbsent(request.getUserId(), request.getPlanId(), json));
        } catch (Exception exception) {
            return ApiResponse.error(500, "保存计划失败: " + exception.getMessage());
        }
    }
}
