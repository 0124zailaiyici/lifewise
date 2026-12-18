package com.lifewise.repository;

import com.lifewise.entity.PantryItem;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface PantryItemRepository extends JpaRepository<PantryItem, Long> {

    List<PantryItem> findByUserIdOrderByIdAsc(Long userId);

    void deleteByUserId(Long userId);
}
