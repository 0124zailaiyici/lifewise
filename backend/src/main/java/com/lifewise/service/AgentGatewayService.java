package com.lifewise.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.lifewise.config.AgentProperties;
import com.lifewise.dto.AgentApprovalRequest;
import com.lifewise.dto.AgentChatRequest;
import com.lifewise.dto.ConversationResponse;
import com.lifewise.entity.AgentRun;
import com.lifewise.entity.AgentStep;
import com.lifewise.entity.Message;
import com.lifewise.repository.AgentRunRepository;
import com.lifewise.repository.ConversationRepository;
import com.lifewise.repository.MessageRepository;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.stream.Collectors;
import java.util.stream.Stream;

@Slf4j
@Service
@RequiredArgsConstructor
public class AgentGatewayService {

    private final AgentProperties properties;
    private final ObjectMapper objectMapper;
    private final AgentRunService agentRunService;
    private final AgentStepService agentStepService;
    private final AgentRunRepository agentRunRepository;
    private final RateLimitService rateLimitService;
    private final ConversationService conversationService;
    private final ConversationRepository conversationRepository;
    private final MessageRepository messageRepository;

    private HttpClient httpClient;
    private final ExecutorService executor = Executors.newCachedThreadPool(r -> {
        Thread thread = new Thread(r, "agent-gateway");
        thread.setDaemon(true);
        return thread;
    });

    @PostConstruct
    void init() {
        httpClient = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofMillis(properties.getConnectTimeoutMs()))
                .build();
    }

    @PreDestroy
    void shutdown() {
        executor.shutdownNow();
    }

    public SseEmitter stream(Long userId, AgentChatRequest request) {
        if (!rateLimitService.allow(userId)) {
            return errorEmitter("rate_limited", "请求过于频繁，请过一分钟再试");
        }

        String message = request.getMessage() == null ? "" : request.getMessage().trim();
        if (message.isEmpty()) {
            throw new IllegalArgumentException("message 不能为空");
        }
        String scene = hasText(request.getScene()) ? request.getScene() : "other";
        String mode = hasText(request.getMode()) ? request.getMode() : "auto";

        Long conversationId = request.getConversationId();
        if (conversationId == null) {
            String title = message.length() > 50 ? message.substring(0, 50) + "..." : message;
            ConversationResponse conversation = conversationService.createConversation(userId, title, scene);
            conversationId = conversation.getId();
        } else if (conversationRepository.findByIdAndUserId(conversationId, userId).isEmpty()) {
            // 防 IDOR：不能拿别人的 conversationId 往别人的会话里写消息
            throw new IllegalArgumentException("会话不存在或无权访问");
        }

        Message userMessage = new Message();
        userMessage.setConversationId(conversationId);
        userMessage.setRole("user");
        userMessage.setContent(message);
        if (hasText(request.getImageUrl())) {
            userMessage.setImageUrl(request.getImageUrl());
        }
        messageRepository.save(userMessage);

        String requestId = hasText(request.getRequestId())
                ? request.getRequestId()
                : UUID.randomUUID().toString();
        AgentRun run = agentRunService.start(userId, conversationId, requestId, scene, mode, message);

        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("run_id", String.valueOf(run.getId()));
        payload.put("user_id", userId);
        payload.put("conversation_id", conversationId);
        payload.put("message", message);
        payload.put("scene", scene);
        payload.put("mode", mode);
        payload.put("image_url", request.getImageUrl());
        payload.put("request_id", requestId);

        return submitStream(userId, conversationId, run, "/v1/agent/chat", payload);
    }

    public SseEmitter resume(Long userId, AgentApprovalRequest request) {
        if (!rateLimitService.allow(userId)) {
            return errorEmitter("rate_limited", "请求过于频繁，请过一分钟再试");
        }
        if (request.getRunId() == null) {
            return errorEmitter("bad_request", "runId 不能为空");
        }

        AgentRun run = agentRunRepository.findByIdAndUserId(request.getRunId(), userId).orElse(null);
        if (run == null) {
            return errorEmitter("run_not_found", "运行记录不存在");
        }
        if (!"waiting_approval".equals(run.getStatus())) {
            return errorEmitter("run_not_waiting", "该请求不在等待审批状态");
        }

        Long conversationId = request.getConversationId() != null
                ? request.getConversationId()
                : run.getConversationId();
        if (conversationId == null) {
            return errorEmitter("bad_request", "conversationId 不能为空");
        }

        Map<String, Object> decision = new LinkedHashMap<>();
        decision.put("approved", Boolean.TRUE.equals(request.getApproved()));

        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("run_id", String.valueOf(run.getId()));
        payload.put("user_id", userId);
        payload.put("conversation_id", conversationId);
        payload.put("decision", decision);

        return submitStream(userId, conversationId, run, "/v1/agent/resume", payload);
    }

    private SseEmitter submitStream(Long userId, Long conversationId, AgentRun run,
                                    String path, Map<String, Object> payload) {
        SseEmitter emitter = new SseEmitter(0L);
        AtomicBoolean closed = new AtomicBoolean(false);
        AtomicBoolean waitingApproval = new AtomicBoolean(false);

        emitter.onCompletion(() -> closed.set(true));
        emitter.onTimeout(() -> {
            closed.set(true);
            emitter.complete();
        });
        emitter.onError(error -> closed.set(true));

        executor.submit(() -> {
            long started = System.currentTimeMillis();
            StringBuilder answer = new StringBuilder();
            Map<String, AgentStep> toolSteps = new HashMap<>();
            Map<String, Long> toolStartedAt = new HashMap<>();
            AtomicInteger stepNo = new AtomicInteger(0);
            AtomicInteger toolCount = new AtomicInteger(0);
            AtomicLong tokenIn = new AtomicLong(0);
            AtomicLong tokenOut = new AtomicLong(0);

            try {
                HttpRequest httpRequest = HttpRequest.newBuilder()
                        .uri(URI.create(stripTrailingSlash(properties.getBaseUrl()) + path))
                        .timeout(Duration.ofMillis(properties.getRequestTimeoutMs()))
                        .header("Content-Type", "application/json")
                        .header("Accept", "text/event-stream")
                        .header("X-Internal-Token", properties.getInternalToken())
                        .header("X-User-Id", String.valueOf(userId))
                        .POST(HttpRequest.BodyPublishers.ofString(
                                objectMapper.writeValueAsString(payload)))
                        .build();

                HttpResponse<Stream<String>> response =
                        httpClient.send(httpRequest, HttpResponse.BodyHandlers.ofLines());

                if (response.statusCode() >= 400) {
                    String errorBody;
                    try (Stream<String> errorLines = response.body()) {
                        errorBody = errorLines.limit(20).collect(Collectors.joining("\n"));
                    }
                    sendEvent(emitter, "error", Map.of(
                            "code", "agent_http_" + response.statusCode(),
                            "message", "Agent 服务返回错误: " + errorBody,
                            "retryable", true));
                    agentRunService.finish(run, answer.toString(),
                            "agent http " + response.statusCode(),
                            System.currentTimeMillis() - started);
                    completeQuietly(emitter);
                    return;
                }

                String currentEvent = "message";
                StringBuilder data = new StringBuilder();
                try (Stream<String> lines = response.body()) {
                    for (String line : (Iterable<String>) lines::iterator) {
                        if (closed.get()) {
                            break;
                        }
                        if (line.isEmpty()) {
                            dispatch(emitter, currentEvent, data.toString(), answer,
                                    run, toolSteps, toolStartedAt, stepNo, waitingApproval,
                                    toolCount, tokenIn, tokenOut);
                            currentEvent = "message";
                            data.setLength(0);
                        } else if (line.startsWith("event:")) {
                            currentEvent = line.substring(6).trim();
                        } else if (line.startsWith("data:")) {
                            if (data.length() > 0) {
                                data.append('\n');
                            }
                            data.append(line.substring(5).trim());
                        }
                    }
                }
                if (!closed.get() && data.length() > 0) {
                    dispatch(emitter, currentEvent, data.toString(), answer,
                            run, toolSteps, toolStartedAt, stepNo, waitingApproval,
                            toolCount, tokenIn, tokenOut);
                }

                run.setToolCount(toolCount.get());
                run.setTokenIn(tokenIn.get());
                run.setTokenOut(tokenOut.get());

                if (waitingApproval.get()) {
                    agentRunService.markWaitingApproval(run, System.currentTimeMillis() - started);
                } else {
                    if (!closed.get() && answer.length() > 0) {
                        Message assistantMessage = new Message();
                        assistantMessage.setConversationId(conversationId);
                        assistantMessage.setRole("assistant");
                        assistantMessage.setContent(answer.toString());
                        messageRepository.save(assistantMessage);
                    }
                    agentRunService.finish(run, answer.toString(), null,
                            System.currentTimeMillis() - started);
                }
                completeQuietly(emitter);
            } catch (Exception error) {
                log.warn("agent stream failed: {}", error.toString());
                try {
                    sendEvent(emitter, "error", Map.of(
                            "code", "agent_unreachable",
                            "message", rootMessage(error),
                            "retryable", true));
                } catch (Exception ignored) {
                    // 客户端可能已经断开
                }
                agentRunService.finish(run, answer.toString(), rootMessage(error),
                        System.currentTimeMillis() - started);
                completeQuietly(emitter);
            }
        });

        return emitter;
    }

    private void dispatch(SseEmitter emitter, String event, String data, StringBuilder answer,
                          AgentRun run, Map<String, AgentStep> toolSteps,
                          Map<String, Long> toolStartedAt, AtomicInteger stepNo,
                          AtomicBoolean waitingApproval, AtomicInteger toolCount,
                          AtomicLong tokenIn, AtomicLong tokenOut)
            throws IOException {
        if (data == null || data.isEmpty()) {
            return;
        }
        String name = event == null || event.isBlank() ? "message" : event;
        emitter.send(SseEmitter.event().name(name).data(data));

        if ("token".equals(name)) {
            try {
                JsonNode node = objectMapper.readTree(data);
                answer.append(node.path("delta").asText(""));
            } catch (Exception ignored) {
                // 非 JSON 的 token 事件不影响主流程
            }
            return;
        }

        if ("usage".equals(name)) {
            try {
                JsonNode node = objectMapper.readTree(data);
                tokenIn.set(node.path("input_tokens").asLong(0));
                tokenOut.set(node.path("output_tokens").asLong(0));
            } catch (Exception ignored) {
                // ignore malformed usage
            }
            return;
        }

        if ("approval_required".equals(name)) {
            waitingApproval.set(true);
            for (AgentStep step : toolSteps.values()) {
                agentStepService.markWaiting(step);
            }
            toolSteps.clear();
            toolStartedAt.clear();
            return;
        }

        if ("tool_start".equals(name) || "tool_end".equals(name)) {
            try {
                JsonNode node = objectMapper.readTree(data);
                String callId = node.path("call_id").asText("");
                if (callId.isBlank()) {
                    callId = "call-" + stepNo.get();
                }
                if ("tool_start".equals(name)) {
                    toolCount.incrementAndGet();
                    AgentStep step = agentStepService.start(
                            run.getId(),
                            stepNo.incrementAndGet(),
                            callId,
                            node.path("name").asText(""),
                            node.path("input").toString());
                    toolSteps.put(callId, step);
                    toolStartedAt.put(callId, System.currentTimeMillis());
                } else {
                    AgentStep step = toolSteps.remove(callId);
                    if (step != null) {
                        long toolStarted = toolStartedAt.getOrDefault(callId, System.currentTimeMillis());
                        agentStepService.finish(
                                step,
                                node.path("output").asText(""),
                                System.currentTimeMillis() - toolStarted);
                        toolStartedAt.remove(callId);
                    }
                }
            } catch (Exception ignored) {
                // 审计失败不阻断主链路
            }
        }
    }

    private SseEmitter errorEmitter(String code, String message) {
        SseEmitter emitter = new SseEmitter(0L);
        try {
            sendEvent(emitter, "error", Map.of(
                    "code", code,
                    "message", message,
                    "retryable", true));
        } catch (Exception ignored) {
            // ignore
        }
        completeQuietly(emitter);
        return emitter;
    }

    private void sendEvent(SseEmitter emitter, String name, Object payload) throws IOException {
        emitter.send(SseEmitter.event().name(name).data(objectMapper.writeValueAsString(payload)));
    }

    private void completeQuietly(SseEmitter emitter) {
        try {
            emitter.complete();
        } catch (Exception ignored) {
            // 已断开
        }
    }

    private String stripTrailingSlash(String value) {
        return value == null ? "" : value.replaceAll("/+$", "");
    }

    private boolean hasText(String value) {
        return value != null && !value.trim().isEmpty();
    }

    private String rootMessage(Throwable throwable) {
        Throwable current = throwable;
        while (current.getCause() != null && current.getCause() != current) {
            current = current.getCause();
        }
        String message = current.getMessage();
        return message == null || message.isBlank()
                ? current.getClass().getSimpleName()
                : message;
    }
}
