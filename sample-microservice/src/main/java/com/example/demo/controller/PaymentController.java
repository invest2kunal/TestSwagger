package com.example.demo.controller;

import com.example.demo.config.PaymentRules;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Set;

@RestController
@RequestMapping("/api")
public class PaymentController {

    private static final Logger log = LoggerFactory.getLogger(PaymentController.class);
    private static final double AMOUNT_THRESHOLD_USD = 1_212_121_212;
    private static final Set<String> ALLOWED_PAYMENT_METHODS = Set.of("mastercard", "visa", "paypal", "rupee");
    private static final ObjectMapper JSON = new ObjectMapper();

    @Value("${payment.rules-path:../jira_integration/sampleyaml/validation_rules.json}")
    private String rulesPath;

    private final PaymentRules paymentRules;

    public PaymentController(PaymentRules paymentRules) {
        this.paymentRules = paymentRules;
    }

    private record ValidationResult(String reason, int statusCode) {
        static ValidationResult reject(String reason) {
            return new ValidationResult(reason, HttpStatus.BAD_REQUEST.value());
        }

        static ValidationResult reject(String reason, int statusCode) {
            return new ValidationResult(reason, statusCode);
        }
    }

    @PostMapping("/payment")
    public ResponseEntity<?> createPayment(@RequestBody Map<String, Object> body) {
        System.out.println("========== Payment API ==========");
        System.out.println("[API] Incoming request: " + body);

        log.info("Incoming payload: {}", body);

        // 1. Check simulator rules: if request matches a rule, return configured response
        Map<String, Object> simulatorResponse = findMatchingSimulatorRule(body);
        if (simulatorResponse != null) {
            String status = (String) simulatorResponse.getOrDefault("status", "approved");
            Object reason = simulatorResponse.get("reason");
            System.out.println("[API] Simulator match: returning " + status + (reason != null ? " (reason: " + reason + ")" : ""));
            if ("rejected".equalsIgnoreCase(status)) {
                return ResponseEntity.status(HttpStatus.BAD_REQUEST)
                        .body(Map.of("status", "rejected", "reason", reason != null ? reason : "as per simulator", "payload", body));
            }
            return ResponseEntity.ok().body(Map.of("status", "approved", "payload", body));
        }

        // 2. No simulator match: apply normal validation
        ValidationResult result = validatePayment(body);
        ResponseEntity<?> response;
        if (result != null) {
            log.info("Payment rejected: {}", result.reason());
            response = ResponseEntity.status(result.statusCode())
                    .body(Map.of("status", "rejected", "reason", result.reason(), "payload", body));
        } else {
            response = ResponseEntity.ok().body(Map.of("status", "approved", "payload", body));
        }
        System.out.println("[API] No simulator match, validation result: " + response.getBody());
        System.out.println("====================================");
        return response;
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> findMatchingSimulatorRule(Map<String, Object> body) {
        Path simPath = Path.of(rulesPath).getParent().resolve("simulator_rules.json");
        if (!Files.exists(simPath)) return null;
        try {
            var root = JSON.readValue(Files.readString(simPath), Map.class);
            var rules = (List<Map<String, Object>>) root.get("rules");
            if (rules == null) return null;
            for (var rule : rules) {
                var req = (Map<String, Object>) rule.get("request");
                if (req != null && mapsMatch(body, req)) {
                    return (Map<String, Object>) rule.get("response");
                }
            }
        } catch (IOException e) {
            log.debug("Could not load simulator rules: {}", e.getMessage());
        }
        return null;
    }

    private boolean mapsMatch(Map<String, Object> a, Map<String, Object> b) {
        if (a.size() != b.size()) return false;
        for (String k : a.keySet()) {
            if (!b.containsKey(k)) return false;
            if (!valuesMatch(a.get(k), b.get(k))) return false;
        }
        return true;
    }

    private boolean valuesMatch(Object a, Object b) {
        if (a == null && b == null) return true;
        if (a == null || b == null) return false;
        if (a instanceof Number && b instanceof Number) {
            return Math.abs(((Number) a).doubleValue() - ((Number) b).doubleValue()) < 1e-9;
        }
        return String.valueOf(a).equals(String.valueOf(b));
    }

    private ValidationResult validatePayment(Map<String, Object> body) {
        String currency = getString(body, "currency");
        String pm = getString(body, "paymentMethod");
        Double amount = getAmount(body);

        // 0. paymentMethod must be MasterCard, Visa, Paypal, or RUPEE (case insensitive)
        if (pm == null || pm.isEmpty() || !ALLOWED_PAYMENT_METHODS.contains(pm.toLowerCase())) {
            return ValidationResult.reject("Status 501 - paymentMethod invalid", 501);
        }

        // 1. amount > 1212121212 USD -> "above amount"
        if (amount != null && "USD".equalsIgnoreCase(currency) && amount > AMOUNT_THRESHOLD_USD) {
            return ValidationResult.reject("above amount");
        }

        // 2. paymentMethod JCB + currency USD -> "MOP and current mismatch - not allowed"
        if ("JCB".equalsIgnoreCase(pm) && "USD".equalsIgnoreCase(currency)) {
            return ValidationResult.reject("MOP and current mismatch - not allowed");
        }

        // 3. paymentMethod Visa + currency INR -> "MOP and current mismatch - not allowed"
        if ("Visa".equalsIgnoreCase(pm) && "INR".equalsIgnoreCase(currency)) {
            return ValidationResult.reject("MOP and current mismatch - not allowed");
        }

        // 4. paymentMethod rupee + currency USD + amount -1 -> "MOP and current mismatch - not allowed"
        if ("rupee".equalsIgnoreCase(pm) && "USD".equalsIgnoreCase(currency) && amount != null && amount == -1) {
            return ValidationResult.reject("MOP and current mismatch - not allowed");
        }

        // 5. paymentMethod rupee + currency INR + amount -1 -> "invalid amount in INR status code 1000"
        if ("rupee".equalsIgnoreCase(pm) && "INR".equalsIgnoreCase(currency) && amount != null && amount == -1) {
            return ValidationResult.reject("invalid amount in INR status code 1000", 1000);
        }

        // 6. paymentMethod JCB (simple) -> "MOP not allowed"
        if ("JCB".equalsIgnoreCase(pm)) {
            return ValidationResult.reject("MOP not allowed");
        }

        // 7. paymentMethod EUR + currency USD + amount between 999 and 1100 -> "On hold due to 3DS"
        if ("EUR".equalsIgnoreCase(pm) && "USD".equalsIgnoreCase(currency)
                && amount != null && amount >= 999 && amount <= 1100) {
            return ValidationResult.reject("On hold due to 3DS");
        }

        // Currency length
        if (currency != null && !currency.isEmpty()) {
            int maxBytes = paymentRules.getCurrencyMaxBytes();
            if (currency.getBytes().length > maxBytes) {
                return ValidationResult.reject("rejected-bad currency");
            }
        }

        // Reject payment methods from config (e.g. rupee)
        for (String rejected : paymentRules.getRejectPaymentMethods()) {
            if (rejected != null && rejected.equalsIgnoreCase(pm)) {
                return ValidationResult.reject("rejected-MOP not allowed");
            }
        }

        // Invalid amount (non-numeric)
        if (body.containsKey("amount") && amount == null) {
            return ValidationResult.reject("rejected-incorrect amount");
        }

        // Amount must be positive (configurable)
        if (paymentRules.isAmountMustBePositive() && amount != null && amount <= 0) {
            return ValidationResult.reject("rejected-incorrect amount");
        }

        return null;
    }

    private String getString(Map<String, Object> body, String key) {
        Object o = body.get(key);
        return o != null ? String.valueOf(o).trim() : null;
    }

    private Double getAmount(Map<String, Object> body) {
        Object amtObj = body.get("amount");
        if (amtObj == null) return null;
        if (amtObj instanceof Number) {
            return ((Number) amtObj).doubleValue();
        }
        try {
            return Double.parseDouble(String.valueOf(amtObj));
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
