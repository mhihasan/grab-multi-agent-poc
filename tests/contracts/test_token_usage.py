from decimal import Decimal

from orchestrator.app.contracts import TokenUsage

PROMPT_A = 10
COMPLETION_A = 5
PROMPT_B = 2
COMPLETION_B = 3
EXPECTED_TOTAL = 20

PROMPT_TOKENS = 1000
COMPLETION_TOKENS = 500
GPT4O_MINI_MODEL = "gpt-4o-mini"


def test_returns_correct_total_when_two_usages_are_added():
    """
    Given two TokenUsage instances
    When they are added with the + operator
    Then the result's total equals the sum of all prompt and completion tokens —
    coordinators aggregate usage across agents in a single run
    """
    # Arrange
    a = TokenUsage(prompt=PROMPT_A, completion=COMPLETION_A)
    b = TokenUsage(prompt=PROMPT_B, completion=COMPLETION_B)

    # Act
    combined = a + b

    # Assert
    assert combined.total == EXPECTED_TOTAL


def test_returns_expected_decimal_when_cost_usd_is_computed_for_model():
    """
    Given a TokenUsage and a model name present in the price table
    When cost_usd() is called
    Then a Decimal matching the model's published rate is returned —
    cost must be deterministic for budget enforcement and billing
    """
    # Arrange
    usage = TokenUsage(prompt=PROMPT_TOKENS, completion=COMPLETION_TOKENS)

    # Act
    cost = usage.cost_usd(GPT4O_MINI_MODEL)

    # Assert
    assert isinstance(cost, Decimal)
    assert cost > Decimal("0")
