package com.lifewise.repository;

import com.lifewise.entity.AgentRun;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface AgentRunRepository extends JpaRepository<AgentRun, Long> {

    List<AgentRun> findTop20ByUserIdOrderByCreatedAtDesc(Long userId);

    Optional<AgentRun> findByIdAndUserId(Long id, Long userId);
}
