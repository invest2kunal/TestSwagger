# Payment API Test Payloads

Generated from `paymentapi.yaml` (Swagger 2.0 spec).

## Payload files

- **payment_test_payloads.json** – Test cases for `POST /v1/payments/payment`

## Categories

| Category  | Count | Purpose |
|-----------|-------|---------|
| **positive** | 7 | Valid payloads expecting 200/201 |
| **negative** | 14 | Invalid payloads expecting 400/422 |
| **boundary** | 12 | Edge cases (min/max, empty, overflow) |

## Regenerate payloads

```bash
python jira_integration/payload_generator.py
```

## Run API tests

```bash
pip install pytest requests
export PAYMENT_API_BASE_URL=https://your-api-host/v1/payments  # optional
pytest jira_integration/tests/test_payment_api.py -v
```
