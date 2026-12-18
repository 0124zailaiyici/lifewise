package com.lifewise.dto;

import lombok.Data;

@Data
public class AgentApprovalRequest {

    private Long runId;

    private Long conversationId;

    private Boolean approved;
}
