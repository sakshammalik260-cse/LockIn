"""FR-11/NFR-04. Reviewed-example scripts exercise the port, not model reasoning."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from lockin_api.mentor.contracts import (
    Cancellation,
    TeachingBlock,
    TeachingIntent,
    TeachingLevel,
    TutorFailure,
    TutorRequest,
    TutorResponse,
    TutorUsage,
)


class TutorProvider(Protocol):
    def generate(
        self, request: TutorRequest, cancellation: Cancellation
    ) -> TutorResponse | TutorFailure: ...


Outcome = Literal[
    "success",
    "transient",
    "permanent",
    "unsupported",
    "malformed",
    "invalid_citation",
    "timeout",
    "unknown",
]

# Synthetic questions and authored responses. The exact question matters: unknown
# text never falls through to a plausible-looking answer for a different exercise.
EXAMPLES = {
    "How does a Python loop work?": (
        "A loop repeats a step. In Python, a for loop takes one item at a time. First pick the item, then run the indented body.",
        "For x in [2, 4], adding x to a total initially at zero gives 2 then 6. A for loop avoids maintaining a separate index.",
        "Iteration over n items costs O(n) with constant work per item. An iterator can avoid copying the input, but may be single-use.",
    ),
    "How does a stack work?": (
        "A stack holds items. Push adds an item on top. Pop takes the top item off first.",
        "Push A, then B. Pop returns B and leaves A. Use a stack when the newest pending action should be undone first.",
        "An array-backed stack has amortized O(1) push and O(1) end-pop. Resizing can make a single push linear. A linked stack trades locality for stable insertion cost.",
    ),
    "How do I solve 2x + 4 = 10?": (
        "An equation says two sides are equal. Subtract 4 from each side to get 2x = 6. Divide both sides by 2 to get x = 3.",
        "Undo addition before multiplication. Subtract 4 to obtain 2x = 6, then divide by 2. Substitution gives 2(3) + 4 = 10.",
        "For ax + b = c over the reals with a nonzero, x = (c - b)/a. Here a = 2, so the solution is unique. A zero coefficient would require a separate case.",
    ),
    "How does Ohm's law work?": (
        "Voltage pushes charge through a resistor. Current measures the flow. Divide voltage by resistance to find current.",
        "With a 6 V supply across a 3 ohm resistor, I = V/R gives 2 A. Use the voltage across that resistor and keep the units consistent.",
        "The linear model assumes constant resistance. At 6 V and 3 ohms it predicts 2 A and 12 W. Heating can change resistance, so check the operating range.",
    ),
}
EXERCISE = "Find the sum of 2 and 4."
HINTS = (
    "What total would you start with before adding either number?",
    "Use an accumulator. Each addition updates the previous total.",
    "Start at 0. After adding 2 the total is 2. Now add the remaining number.",
)


def _teach(request: TutorRequest) -> TeachingBlock | None:
    intent, question = request.intent, request.question
    if intent == TeachingIntent.EXPLAIN and question in EXAMPLES:
        index = (
            TeachingLevel.BEGINNER,
            TeachingLevel.INTERMEDIATE,
            TeachingLevel.ADVANCED,
        ).index(request.level)
        return TeachingBlock(kind="explanation", text=EXAMPLES[question][index])
    if intent == TeachingIntent.SOCRATIC and question == "How does a stack work?":
        return TeachingBlock(
            kind="question",
            text="If you push A and then B, which item is on top when you pop?",
        )
    if intent == TeachingIntent.HINT and question == EXERCISE and request.hint_step:
        return TeachingBlock(kind="hint", text=HINTS[request.hint_step - 1])
    if (
        intent == TeachingIntent.CODE_EXPLANATION
        and question == "for n in [2, 4]: print(n)"
    ):
        return TeachingBlock(
            kind="explanation",
            text="The loop binds n to 2 and then 4. Each iteration prints its current value on a separate line.",
        )
    if (
        intent == TeachingIntent.MISCONCEPTION
        and question == "Does a stack remove the oldest item first?"
    ):
        return TeachingBlock(
            kind="explanation",
            text="A stack removes the newest item first. A queue removes the oldest first. Try pushing A then B and comparing the two orders.",
        )
    if intent == TeachingIntent.PRACTICE and question == "Give me a stack exercise.":
        return TeachingBlock(
            kind="practice",
            text="Push 3, push 5, pop once, then push 7. Which value is on top? Explain each step. This exercise is ungraded.",
        )
    if (
        intent == TeachingIntent.ROADMAP
        and question == "What should I study next?"
        and request.context.role
        and request.context.skills
    ):
        return TeachingBlock(
            kind="recommendation",
            basis="inference",
            text=f"For {request.context.role}, check the prerequisites for {request.context.skills[0]}. If proficiency is unknown, start with a diagnostic.",
        )
    if (
        intent == TeachingIntent.REVISION
        and question == "What is due for review?"
        and request.context.due
    ):
        return TeachingBlock(
            kind="recommendation",
            basis="inference",
            text=f"Try a short recall exercise for {request.context.due[0]}. Then compare your explanation with a reviewed lesson.",
        )
    return None


@dataclass(frozen=True, slots=True)
class FixtureProvider:
    """Scripted attempt outcomes. No input-dependent external calls or token estimates."""

    outcomes: tuple[Outcome, ...] = ("success",)

    def __post_init__(self):
        if (
            type(self.outcomes) is not tuple
            or not 1 <= len(self.outcomes) <= 3
            or any(
                o
                not in (
                    "success",
                    "transient",
                    "permanent",
                    "unsupported",
                    "malformed",
                    "invalid_citation",
                    "timeout",
                    "unknown",
                )
                for o in self.outcomes
            )
        ):
            raise ValueError("fixture_outcome_invalid")

    def generate(
        self, request: TutorRequest, cancellation: Cancellation
    ) -> TutorResponse | TutorFailure:
        if cancellation.is_cancelled():
            return TutorFailure(code="deadline_exceeded")
        outcome = self.outcomes[min(request.attempt, len(self.outcomes)) - 1]
        usage = TutorUsage(input_tokens=32, output_tokens=0)
        if outcome == "transient":
            return TutorFailure(
                code="provider_unavailable", retryable=True, usage=usage
            )
        if outcome == "permanent":
            return TutorFailure(code="provider_rejected", usage=usage)
        if outcome == "timeout":
            return TutorFailure(code="deadline_exceeded")
        if outcome == "unknown":
            return TutorFailure(code="dispatch_unknown")
        block = _teach(request)
        if outcome == "unsupported" or block is None:
            return TutorFailure(code="unsupported", usage=usage)
        if outcome == "malformed":
            # Deliberate protocol violation for boundary tests.
            return TutorResponse.model_construct(
                request_id=request.request_id,
                operation_id=request.operation_id,
                provider=request.provider,
                model_version=request.model_version,
                usage=usage,
                blocks=(),
            )
        handles: tuple[str, ...] = ()
        blocks: tuple[TeachingBlock, ...] = (block,)
        if request.passages or outcome == "invalid_citation":
            handle = (
                request.passages[0][0]
                if outcome != "invalid_citation"
                else "s1-" + "0" * 32
            )
            handles = (handle,)
            if request.passages:
                blocks += (
                    TeachingBlock(
                        kind="explanation",
                        basis="source",
                        source_index=1,
                        text=request.passages[0][1],
                    ),
                )
            else:
                blocks += (
                    TeachingBlock(
                        kind="explanation",
                        basis="source",
                        source_index=1,
                        text="Unverified fixture reference.",
                    ),
                )
        return TutorResponse(
            request_id=request.request_id,
            operation_id=request.operation_id,
            provider=request.provider,
            model_version=request.model_version,
            blocks=blocks,
            handles=handles,
            usage=TutorUsage(input_tokens=32, output_tokens=24),
        )
