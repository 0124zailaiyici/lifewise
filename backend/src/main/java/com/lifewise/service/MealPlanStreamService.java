package com.lifewise.service;

import com.lifewise.entity.MealPlan;
import jakarta.annotation.PostConstruct;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.data.redis.connection.stream.Consumer;
import org.springframework.data.redis.connection.stream.MapRecord;
import org.springframework.data.redis.connection.stream.ReadOffset;
import org.springframework.data.redis.connection.stream.StreamOffset;
import org.springframework.data.redis.connection.stream.StreamReadOptions;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Slf4j
@Service
@RequiredArgsConstructor
public class MealPlanStreamService {

    private static final String STREAM = "stream:meal-plan-events";
    private static final String GROUP = "meal-plan-workers";
    private static final String CONSUMER = "worker-1";

    private final ObjectProvider<StringRedisTemplate> redisProvider;

    @PostConstruct
    void init() {
        ensureGroup();
    }

    public void publish(MealPlan plan) {
        StringRedisTemplate redis = redisProvider.getIfAvailable();
        if (redis == null) {
            return;
        }
        try {
            Map<String, String> fields = new LinkedHashMap<>();
            fields.put("planId", plan.getPlanId());
            fields.put("userId", String.valueOf(plan.getUserId()));
            fields.put("createdAt", String.valueOf(plan.getCreatedAt()));
            redis.opsForStream().add(STREAM, fields);
        } catch (Exception exception) {
            log.warn("publish meal plan event failed: {}", exception.toString());
        }
    }

    @Scheduled(fixedDelay = 5000)
    public void consume() {
        StringRedisTemplate redis = redisProvider.getIfAvailable();
        if (redis == null) {
            return;
        }
        ensureGroup();
        try {
            List<MapRecord<String, Object, Object>> records = redis.opsForStream().read(
                    Consumer.from(GROUP, CONSUMER),
                    StreamReadOptions.empty().count(10),
                    StreamOffset.create(STREAM, ReadOffset.lastConsumed()));
            if (records == null || records.isEmpty()) {
                return;
            }
            for (MapRecord<String, Object, Object> record : records) {
                log.info("meal plan event consumed: id={} body={}", record.getId(), record.getValue());
                redis.opsForStream().acknowledge(STREAM, GROUP, record.getId());
            }
        } catch (Exception exception) {
            log.debug("consume meal plan event failed: {}", exception.toString());
        }
    }

    private void ensureGroup() {
        StringRedisTemplate redis = redisProvider.getIfAvailable();
        if (redis == null) {
            return;
        }
        try {
            redis.opsForStream().createGroup(STREAM, ReadOffset.from("0"), GROUP);
        } catch (Exception ignored) {
            // 组已存在或 stream 尚未创建，下次消费时会再试
        }
    }
}
