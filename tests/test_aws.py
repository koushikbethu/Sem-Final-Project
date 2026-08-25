from production.aws import estimated_savings, tags


def test_tags_are_case_insensitive_and_savings_are_defined():
    assert tags([{"Key": "Owner", "Value": "team@example.com"}]) == {"owner": "team@example.com"}
    assert estimated_savings("Elastic IP") == 3.6
    assert estimated_savings("unknown") == 0.0
