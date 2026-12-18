package com.lifewise.service;

import com.lifewise.config.AgentProperties;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

@Service
@RequiredArgsConstructor
public class RateLimitService {

    private final ObjectProvider<StringRedisTemplate> redisProvider;
    private final AgentProperties agentProperties;
    private final Map<Long, Window> fallback = new ConcurrentHashMap<>();

    public boolean allow(Long userId) {
        int limit = Math.max(1, agentProperties.getRateLimitPerMinute());
        long minute = System.currentTimeMillis() / 60_000;
        String key = "rate:agent:" + userId + ":" + minute;

        StringRedisTemplate redis = redisProvider.getIfAvailable();
        if (redis != null) {
            try {
                Long count = redis.opsForValue().increment(key);
                if (count != null && count == 1L) {
                    redis.expire(key, Duration.ofMinutes(2));
                }
                return count == null || count <= limit;
            } catch (Exception ignored) {
                // Redis 不可用时退回本地内存限流
            }
        }

        Window window = fallback.computeIfAbsent(userId, id -> new Window());
        synchronized (window) {
            if (window.minute != minute) {
                window.minute = minute;
                window.count = 0;
            }
            window.count++;
            return window.count <= limit;
        }
    }

    private static class Window {
        private long minute;
        private int count;
    }
}
