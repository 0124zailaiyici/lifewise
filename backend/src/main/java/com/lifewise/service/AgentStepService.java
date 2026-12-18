package com.lifewise.service;

import com.lifewise.entity.AgentStep;
import com.lifewise.repository.AgentStepRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
public class AgentStepService {

    private final AgentStepRepository agentStepRepository;

    public AgentStep start(Long runId, int stepNo, String callId, String name, String input) {
        AgentStep step = new AgentStep();
        step.setRunId(runId);
        step.setStepNo(stepNo);
        step.setType("tool");
        step.setCallId(callId);
        step.setName(name);
        step.setInputText(input);
        step.setStatus("running");
        return agentStepRepository.save(step);
    }

    public void finish(AgentStep step, String output, long latencyMs) {
        step.setOutputText(output);
        step.setLatencyMs(latencyMs);
        step.setStatus("ok");
        agentStepRepository.save(step);
    }

    public void markWaiting(AgentStep step) {
        step.setStatus("waiting_approval");
        agentStepRepository.save(step);
    }
}
