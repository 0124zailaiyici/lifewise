package com.lifewise.config;

import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

@Data
@Component
@ConfigurationProperties(prefix = "agent")
public class AgentProperties {

    private String baseUrl = "http://127.0.0.1:8000";

    private String internalToken = "dev-token";

    private int connectTimeoutMs = 5000;

    private int requestTimeoutMs = 120000;

    private int rateLimitPerMinute = 20;
}
