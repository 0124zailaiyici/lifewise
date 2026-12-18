package com.lifewise.service;

import com.lifewise.entity.AgentRun;
import com.lifewise.repository.AgentRunRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;

@Service
@RequiredArgsConstructor
public class AgentRunService {

    private final AgentRunRepository agentRunRepository;

    public AgentRun start(Long userId, Long conversationId, String requestId,
                          String scene, String mode, String input) {
        AgentRun run = new AgentRun();
        run.setUserId(userId);
        run.setConversationId(conversationId);
        run.setRequestId(requestId);
        run.setScene(scene);
        run.setMode(mode);
        run.setStatus("running");
        run.setInputText(input);
        return agentRunRepository.save(run);
    }

    public void markWaitingApproval(AgentRun run, long latencyMs) {
        run.setStatus("waiting_approval");
        run.setLatencyMs(latencyMs);
        agentRunRepository.save(run);
    }

    public void finish(AgentRun run, String output, String error, long latencyMs) {
        run.setOutputText(output);
        run.setErrorMessage(error == null ? null : truncate(error, 500));
        run.setLatencyMs(latencyMs);
        run.setStatus(error == null ? "done" : "error");
        run.setFinishedAt(LocalDateTime.now());
        agentRunRepository.save(run);
    }

    private String truncate(String value, int max) {
        return value.length() <= max ? value : value.substring(0, max);
    }
}
