package com.lifewise.service;

import com.lifewise.dto.PantryItemRequest;
import com.lifewise.entity.PantryItem;
import com.lifewise.repository.PantryItemRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

@Service
@RequiredArgsConstructor
public class PantryService {

    private final PantryItemRepository pantryItemRepository;

    public List<PantryItem> list(Long userId) {
        return pantryItemRepository.findByUserIdOrderByIdAsc(userId);
    }

    @Transactional
    public List<PantryItem> replace(Long userId, List<PantryItemRequest> items) {
        pantryItemRepository.deleteByUserId(userId);
        List<PantryItem> entities = items.stream().map(item -> {
            PantryItem entity = new PantryItem();
            entity.setUserId(userId);
            entity.setName(item.getName());
            entity.setQuantity(item.getQuantity());
            entity.setUnit(item.getUnit());
            return entity;
        }).toList();
        return pantryItemRepository.saveAll(entities);
    }

    @Transactional
    public List<PantryItem> seedDemo(Long userId) {
        return replace(userId, List.of(
                item("鸡蛋", 6, "个"),
                item("西红柿", 3, "个"),
                item("面条", 500, "g"),
                item("食用油", 500, "ml"),
                item("盐", 200, "g"),
                item("青菜", 300, "g"),
                item("大蒜", 5, "瓣")
        ));
    }

    private PantryItemRequest item(String name, double quantity, String unit) {
        PantryItemRequest request = new PantryItemRequest();
        request.setName(name);
        request.setQuantity(quantity);
        request.setUnit(unit);
        return request;
    }
}
