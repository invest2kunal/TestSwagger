package com.example.demo.config;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PostConstruct;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Collections;
import java.util.List;

@Component
@JsonIgnoreProperties(ignoreUnknown = true)
public class PaymentRules {

    private static final Logger log = LoggerFactory.getLogger(PaymentRules.class);

    @Value("${payment.rules-path:../jira_integration/sampleyaml/validation_rules.json}")
    private String rulesPath;

    private int currencyMaxBytes = 4;
    private List<String> rejectPaymentMethods = List.of("rupee");
    private boolean amountMustBePositive = true;

    @PostConstruct
    public void load() {
        Path path = Path.of(rulesPath);
        if (!Files.exists(path)) {
            path = Path.of("jira_integration/sampleyaml/validation_rules.json");
        }
        if (!Files.exists(path)) {
            log.info("No validation_rules.json found, using defaults");
            return;
        }
        try {
            String json = Files.readString(path);
            var map = new ObjectMapper().readValue(json, new TypeReference<java.util.Map<String, Object>>() {});
            if (map.containsKey("currency_max_bytes")) {
                currencyMaxBytes = ((Number) map.get("currency_max_bytes")).intValue();
            }
            if (map.containsKey("reject_payment_methods")) {
                @SuppressWarnings("unchecked")
                var list = (List<String>) map.get("reject_payment_methods");
                rejectPaymentMethods = list != null ? list : Collections.emptyList();
            }
            if (map.containsKey("amount_must_be_positive")) {
                amountMustBePositive = Boolean.TRUE.equals(map.get("amount_must_be_positive"));
            }
            log.info("Loaded validation rules from {}: currencyMaxBytes={}, rejectMethods={}, amountPositive={}",
                    path, currencyMaxBytes, rejectPaymentMethods, amountMustBePositive);
        } catch (IOException e) {
            log.warn("Could not load validation_rules.json: {}", e.getMessage());
        }
    }

    public int getCurrencyMaxBytes() {
        return currencyMaxBytes;
    }

    public List<String> getRejectPaymentMethods() {
        return rejectPaymentMethods;
    }

    public boolean isAmountMustBePositive() {
        return amountMustBePositive;
    }
}
