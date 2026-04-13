"""
Tests for the AST Analyzer.
Validates Java parsing, method extraction, and filtering logic.
"""

import os

import pytest

from src.core.ast_analyzer import ASTAnalyzer


@pytest.fixture
def analyzer():
    return ASTAnalyzer()


@pytest.fixture
def payment_service_source():
    """Load the PaymentService.java fixture."""
    fixture_path = os.path.join(
        os.path.dirname(__file__), "fixtures", "PaymentService.java"
    )
    with open(fixture_path, "r", encoding="utf-8") as f:
        return f.read()


class TestASTAnalyzer:
    """Test suite for Java AST analysis and filtering."""

    def test_parse_java_source(self, analyzer, payment_service_source):
        """Should successfully parse a valid Java source file."""
        result = analyzer.analyze(payment_service_source, "PaymentService.java")

        assert result.class_name == "PaymentService"
        assert result.package_name == "com.api.payment"
        assert result.fully_qualified_name == "com.api.payment.PaymentService"

    def test_extract_dependencies(self, analyzer, payment_service_source):
        """Should extract constructor-injected dependencies."""
        result = analyzer.analyze(payment_service_source, "PaymentService.java")

        dep_names = [d.class_name for d in result.dependencies]
        assert "PaymentRepository" in dep_names
        assert "ExternalPGClient" in dep_names
        assert "PointCalculator" in dep_names

    def test_filter_excludes_getters(self, analyzer, payment_service_source):
        """Should exclude simple getter methods."""
        result = analyzer.analyze(payment_service_source, "PaymentService.java")

        target_names = [m.name for m in result.target_methods]
        assert "getServiceName" not in target_names

    def test_filter_excludes_setters(self, analyzer, payment_service_source):
        """Should exclude simple setter methods."""
        result = analyzer.analyze(payment_service_source, "PaymentService.java")

        target_names = [m.name for m in result.target_methods]
        assert "setServiceConfig" not in target_names

    def test_filter_excludes_simple_crud(self, analyzer, payment_service_source):
        """Should exclude simple CRUD methods (single repo call)."""
        result = analyzer.analyze(payment_service_source, "PaymentService.java")

        target_names = [m.name for m in result.target_methods]
        assert "findPaymentById" not in target_names
        assert "savePayment" not in target_names

    def test_filter_includes_business_logic(self, analyzer, payment_service_source):
        """Should include methods with branching and external API calls."""
        result = analyzer.analyze(payment_service_source, "PaymentService.java")

        target_names = [m.name for m in result.target_methods]
        assert "processPayment" in target_names

    def test_filter_includes_complex_calculation(self, analyzer, payment_service_source):
        """Should include methods with complex calculation logic."""
        result = analyzer.analyze(payment_service_source, "PaymentService.java")

        target_names = [m.name for m in result.target_methods]
        assert "calculateFee" in target_names

    def test_method_branching_detection(self, analyzer, payment_service_source):
        """Should detect branching in processPayment."""
        result = analyzer.analyze(payment_service_source, "PaymentService.java")

        process_method = next(
            (m for m in result.target_methods if m.name == "processPayment"),
            None,
        )
        assert process_method is not None
        assert process_method.has_branching is True

    def test_handles_syntax_error(self, analyzer):
        """Should handle invalid Java syntax gracefully."""
        result = analyzer.analyze("this is not java", "broken.java")

        assert result.file_path == "broken.java"
        assert result.target_methods == []

    def test_handles_empty_class(self, analyzer):
        """Should handle a class with no methods."""
        source = """
        package com.test;
        public class EmptyClass {
        }
        """
        result = analyzer.analyze(source, "EmptyClass.java")

        assert result.class_name == "EmptyClass"
        assert result.target_methods == []

    def test_minimal_method_with_if(self, analyzer):
        """Should include a minimal method that has an if-statement."""
        source = """
        package com.test;
        public class SimpleService {
            public String check(int value) {
                if (value > 0) {
                    return "positive";
                } else {
                    return "non-positive";
                }
            }
        }
        """
        result = analyzer.analyze(source, "SimpleService.java")

        assert len(result.target_methods) == 1
        assert result.target_methods[0].name == "check"
        assert result.target_methods[0].has_branching is True
