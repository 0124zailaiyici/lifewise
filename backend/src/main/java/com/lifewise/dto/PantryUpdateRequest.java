package com.lifewise.dto;

import jakarta.validation.Valid;
import lombok.Data;

import java.util.ArrayList;
import java.util.List;

@Data
public class PantryUpdateRequest {

    @Valid
    private List<PantryItemRequest> items = new ArrayList<>();
}
