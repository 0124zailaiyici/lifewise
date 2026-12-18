package com.lifewise.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import lombok.Data;

@Data
public class PantryItemRequest {

    @NotBlank
    private String name;

    @NotNull
    private Double quantity;

    private String unit;
}
