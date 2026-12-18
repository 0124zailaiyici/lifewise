package com.lifewise.repository;

import com.lifewise.entity.MealPlan;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface MealPlanRepository extends JpaRepository<MealPlan, Long> {

    Optional<MealPlan> findByPlanId(String planId);

    List<MealPlan> findTop20ByUserIdOrderByCreatedAtDesc(Long userId);
}
