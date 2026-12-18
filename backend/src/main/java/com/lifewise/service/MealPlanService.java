package com.lifewise.service;

import com.lifewise.entity.MealPlan;
import com.lifewise.repository.MealPlanRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

@Service
@RequiredArgsConstructor
public class MealPlanService {

    private final MealPlanRepository mealPlanRepository;
    private final MealPlanStreamService mealPlanStreamService;

    @Transactional
    public MealPlan saveIfAbsent(Long userId, String planId, String planJson) {
        MealPlan existing = mealPlanRepository.findByPlanId(planId).orElse(null);
        if (existing != null) {
            return existing;
        }

        MealPlan plan = new MealPlan();
        plan.setUserId(userId);
        plan.setPlanId(planId);
        plan.setPlanJson(planJson);
        try {
            MealPlan saved = mealPlanRepository.save(plan);
            mealPlanStreamService.publish(saved);
            return saved;
        } catch (DataIntegrityViolationException ignored) {
            // 并发重复提交：唯一约束兜底，返回已存在的那条
            return mealPlanRepository.findByPlanId(planId).orElseThrow();
        }
    }

    public List<MealPlan> list(Long userId) {
        return mealPlanRepository.findTop20ByUserIdOrderByCreatedAtDesc(userId);
    }
}
