package com.lifewise.controller;

import com.lifewise.common.ApiResponse;
import com.lifewise.config.AgentProperties;
import com.lifewise.entity.PantryItem;
import com.lifewise.service.PantryService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/internal/pantry")
@RequiredArgsConstructor
public class InternalPantryController {

    private final PantryService pantryService;
    private final AgentProperties agentProperties;

    @GetMapping("/{userId}")
    public ApiResponse<List<PantryItem>> list(@PathVariable Long userId,
                                              @RequestHeader(value = "X-Internal-Token", required = false) String token) {
        if (!agentProperties.getInternalToken().equals(token)) {
            return ApiResponse.error(401, "bad internal token");
        }
        return ApiResponse.success(pantryService.list(userId));
    }
}
