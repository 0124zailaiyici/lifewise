package com.lifewise.dto;

import jakarta.validation.constraints.NotBlank;
import lombok.Data;

@Data
public class AgentChatRequest {

    @NotBlank(message = "message 不能为空")
    private String message;

    private Long conversationId;

    private String scene;

    private String mode = "auto";

    private String imageUrl;

    private String requestId;
}
