package com.lifewise.controller;

import com.lifewise.common.ApiResponse;
import com.lifewise.dto.PantryUpdateRequest;
import com.lifewise.entity.PantryItem;
import com.lifewise.service.PantryService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/agent/pantry")
@RequiredArgsConstructor
public class AgentPantryController {

    private final PantryService pantryService;

    @GetMapping
    public ApiResponse<List<PantryItem>> list(@RequestAttribute("userId") Long userId) {
        return ApiResponse.success(pantryService.list(userId));
    }

    @PutMapping
    public ApiResponse<List<PantryItem>> replace(@RequestAttribute("userId") Long userId,
                                                 @Valid @RequestBody PantryUpdateRequest request) {
        return ApiResponse.success(pantryService.replace(userId, request.getItems()));
    }

    @PostMapping("/demo")
    public ApiResponse<List<PantryItem>> seedDemo(@RequestAttribute("userId") Long userId) {
        return ApiResponse.success(pantryService.seedDemo(userId));
    }
}
