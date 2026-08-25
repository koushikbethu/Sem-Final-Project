from production.risk import decision, risk_score


def test_low_risk_development_candidate_can_auto_execute():
    assert risk_score("dev", idle_days=30) == 0
    assert decision(risk_score("dev", idle_days=30)) == "auto_execute"


def test_production_irreversible_candidate_is_advisory():
    score = risk_score("production", dependencies=3, irreversible=True, periodic=True, restarted=True, owner_known=False)
    assert score == 100
    assert decision(score) == "advisory"


def test_unknown_owner_increases_risk():
    assert risk_score("staging", owner_known=False) == risk_score("staging", owner_known=True) + 10
