package com.lifewise;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

@EnableScheduling
@SpringBootApplication
public class LifeWiseBackendApplication {

	public static void main(String[] args) {
		SpringApplication.run(LifeWiseBackendApplication.class, args);
	}

}
