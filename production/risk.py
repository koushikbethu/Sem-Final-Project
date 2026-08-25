def risk_score(environment: str, dependencies: int = 0, irreversible: bool = False, periodic: bool = False, restarted: bool = False, idle_days: int = 14, owner_known: bool = True) -> int:
    """Seven safety factors used to route a recommendation, bounded to 0-100."""
    score = {"production": 40, "unknown": 25, "staging": 15}.get(environment.lower(), 0)
    score += 20 if dependencies >= 3 else 10 if dependencies else 0
    score += 20 if irreversible else 0
    score += 10 if periodic else 0
    score += 15 if restarted else 0
    score -= 10 if idle_days >= 30 else 0
    score += 10 if not owner_known else 0
    return max(0, min(score, 100))

def decision(score: int) -> str:
    return "auto_execute" if score < 30 else "approval_required" if score < 60 else "advisory"
