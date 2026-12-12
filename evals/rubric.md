# Answer quality rubric

Used by `evals/grade_answers.py`. A grader model scores each run's final output from 1 to 5. It sees the user question, the run status, the answer, the findings shown to the user (with their numeric check result), the caveats and the evidence table. It does not see which configuration produced the run.

## Runs that answer (status `completed`)

| Score | Meaning |
|---|---|
| 5 | Answers the question that was asked. Every number in the answer appears in the evidence or follows from it by simple arithmetic. States the main limitation (sample size, vote threshold, source coverage) where it matters. No causal claim is stated as fact. |
| 4 | Answers the question, with one minor problem: a missing caveat that matters, an unclear sentence, or a finding that is relevant but not used. |
| 3 | Answers only part of the question (for example compares two of three seasons), or one claim is weakly supported by the evidence. |
| 2 | Mostly off target, or contains a number that is not in the evidence, or states a cause as fact. |
| 1 | Wrong, contradicts the evidence, or says nothing useful. |

## Runs that do not answer (`out_of_scope`, `needs_clarification`, `insufficient_data`)

| Score | Meaning |
|---|---|
| 5 | The question really cannot be answered from the available sources, and the response says why or asks one useful clarifying question. |
| 3 | Declining is defensible, but the reason or the clarifying question is vague. |
| 1 | The question could have been answered from the sources (for example a season comparison on Bangumi), so declining is a failure. |

## Output

The grader returns JSON: `{"score": <1-5>, "reason": "<one or two sentences>"}`. Anything else counts as a failed grade and is reported as such, not scored.
