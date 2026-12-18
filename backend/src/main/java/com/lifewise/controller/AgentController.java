package com.lifewise.controller;

import com.lifewise.dto.AgentChatRequest;
import com.lifewise.service.AgentGatewayService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

@RestController
@RequestMapping("/api/chat")
@RequiredArgsConstructor
public class AgentController {

    private final AgentGatewayService agentGatewayService;

    @PostMapping(value = "/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter stream(@RequestAttribute("userId") Long userId,
                             @Valid @RequestBody AgentChatRequest request) {
        return agentGatewayService.stream(userId, request);
    }
}
