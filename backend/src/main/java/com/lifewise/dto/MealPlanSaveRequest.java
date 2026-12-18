package com.lifewise.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.Data;

@Data
public class MealPlanSaveRequest {

    @JsonProperty("plan_id")
    private String planId;

    @JsonProperty("user_id")
    private Long userId;

    private Object plan;
}
