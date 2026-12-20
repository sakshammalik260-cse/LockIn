"""FR-13: pure approved BKT recurrence; no I/O, weighting, clamping or forgetting."""

from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext

from lockin_api.intelligence.contracts import MasteryError, Parameters, probability

QUANTUM = Decimal("0.000000000000000001")


def update(p: Decimal, correct: bool, parameters: Parameters) -> Decimal:
    p = probability(p)
    if type(correct) is not bool or type(parameters) is not Parameters:
        raise MasteryError("observation_invalid")
    # Revalidation also rejects forged frozen dataclass instances.
    parameters = Parameters(
        parameters.initial_mastery,
        parameters.transition,
        parameters.guess,
        parameters.slip,
    )
    with localcontext(Context(prec=50, rounding=ROUND_HALF_EVEN)):
        a, b = (
            (1 - parameters.slip, parameters.guess)
            if correct
            else (parameters.slip, 1 - parameters.guess)
        )
        denominator = p * a + (1 - p) * b
        if denominator == 0:
            raise MasteryError("impossible_observation")
        posterior = p * a / denominator
        return (posterior + (1 - posterior) * parameters.transition).quantize(QUANTUM)


def replay(observations: tuple[bool, ...], parameters: Parameters) -> Decimal | None:
    p = parameters.initial_mastery
    for correct in observations:
        p = update(p, correct, parameters)
    return p if observations else None
