package com.lifewise.controller;

import com.lifewise.common.ApiResponse;
import com.lifewise.dto.AgentApprovalRequest;
import com.lifewise.entity.AgentRun;
import com.lifewise.repository.AgentRunRepository;
import com.lifewise.repository.AgentStepRepository;
import com.lifewise.service.AgentGatewayService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.util.List;

@RestController
@RequestMapping("/api/agent")
@RequiredArgsConstructor
public class AgentRunController {

    private final AgentRunRepository agentRunRepository;
    private final AgentStepRepository agentStepRepository;
    private final AgentGatewayService agentGatewayService;

    @GetMapping("/runs")
    public ApiResponse<List<AgentRun>> runs(@RequestAttribute("userId") Long userId) {
        return ApiResponse.success(
                agentRunRepository.findTop20ByUserIdOrderByCreatedAtDesc(userId));
    }

    @GetMapping("/runs/{id}/steps")
    public ApiResponse<?> steps(@RequestAttribute("userId") Long userId,
                                @PathVariable Long id) {
        AgentRun run = agentRunRepository.findById(id).orElse(null);
        if (run == null || !run.getUserId().equals(userId)) {
            return ApiResponse.error(404, "run 不存在");
        }
        return ApiResponse.success(agentStepRepository.findByRunIdOrderByStepNoAsc(id));
    }

    @PostMapping(value = "/approve", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter approve(@RequestAttribute("userId") Long userId,
                              @RequestBody AgentApprovalRequest request) {
        return agentGatewayService.resume(userId, request);
    }
}
