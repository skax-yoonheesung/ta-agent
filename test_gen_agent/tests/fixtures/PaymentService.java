package com.api.payment;

import java.math.BigDecimal;

/**
 * Payment Service - 결제 처리 비즈니스 로직.
 * 테스트 생성 대상 예제 클래스.
 */
public class PaymentService {

    private final PaymentRepository paymentRepository;
    private final ExternalPGClient externalPGClient;
    private final PointCalculator pointCalculator;

    public PaymentService(
            PaymentRepository paymentRepository,
            ExternalPGClient externalPGClient,
            PointCalculator pointCalculator) {
        this.paymentRepository = paymentRepository;
        this.externalPGClient = externalPGClient;
        this.pointCalculator = pointCalculator;
    }

    // ── Simple Getter (should be EXCLUDED from test gen) ──────

    public String getServiceName() {
        return "PaymentService";
    }

    // ── Simple CRUD (should be EXCLUDED from test gen) ────────

    public Payment findPaymentById(Long id) {
        return paymentRepository.findById(id);
    }

    public void savePayment(Payment payment) {
        paymentRepository.save(payment);
    }

    // ── Business Logic with branching (should be INCLUDED) ────

    /**
     * 결제 승인 처리.
     * 외부 PG사 타임아웃 시 PaymentFailedException을 던져야 한다.
     */
    public PaymentResult processPayment(PaymentRequest request) {
        if (request == null) {
            throw new IllegalArgumentException("Payment request cannot be null");
        }

        if (request.getAmount().compareTo(BigDecimal.ZERO) <= 0) {
            throw new IllegalArgumentException("Payment amount must be positive");
        }

        // 외부 PG사 호출
        try {
            PGResponse pgResponse = externalPGClient.authorize(
                    request.getCardNumber(),
                    request.getAmount()
            );

            if (pgResponse.isApproved()) {
                // 포인트 적립 계산
                BigDecimal points = pointCalculator.calculatePoints(
                        request.getAmount(),
                        request.getMemberGrade()
                );

                Payment payment = new Payment();
                payment.setTransactionId(pgResponse.getTransactionId());
                payment.setAmount(request.getAmount());
                payment.setPoints(points);
                payment.setStatus("APPROVED");

                paymentRepository.save(payment);

                return new PaymentResult(true, pgResponse.getTransactionId(), points);
            } else {
                return new PaymentResult(false, null, BigDecimal.ZERO);
            }
        } catch (PGTimeoutException e) {
            throw new PaymentFailedException(
                    "Payment failed due to PG timeout: " + e.getMessage(), e
            );
        }
    }

    // ── Complex calculation logic (should be INCLUDED) ────────

    /**
     * 수수료 계산 - 복잡한 비즈니스 로직.
     * 거래 금액, 가맹점 등급, 할인율에 따른 수수료 산정.
     */
    public BigDecimal calculateFee(BigDecimal amount, String merchantGrade, double discountRate) {
        if (amount == null || amount.compareTo(BigDecimal.ZERO) <= 0) {
            throw new IllegalArgumentException("Invalid amount");
        }

        BigDecimal baseRate;
        if ("PREMIUM".equals(merchantGrade)) {
            baseRate = new BigDecimal("0.015");
        } else if ("STANDARD".equals(merchantGrade)) {
            baseRate = new BigDecimal("0.025");
        } else {
            baseRate = new BigDecimal("0.035");
        }

        BigDecimal fee = amount.multiply(baseRate);

        // 할인 적용
        if (discountRate > 0 && discountRate <= 1.0) {
            BigDecimal discount = fee.multiply(BigDecimal.valueOf(discountRate));
            fee = fee.subtract(discount);
        }

        // 최소 수수료 보장
        BigDecimal minFee = new BigDecimal("100");
        if (fee.compareTo(minFee) < 0) {
            fee = minFee;
        }

        return fee;
    }

    // ── Setter (should be EXCLUDED) ───────────────────────────

    public void setServiceConfig(String config) {
        // simple setter
    }
}
