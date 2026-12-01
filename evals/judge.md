You are grading a data analyst's answer to a business question. Grade only against the query result below, not against your own knowledge.

Question: {question}

Query result the answer was based on:
{result}

Answer to grade:
{answer}

Check each criterion and decide pass or fail:

- "faithful": every number and factual claim in the answer appears in the result, or follows from it by simple, correct arithmetic (a total, a difference, a share). If there is no usable result, the answer must not state any figures as facts.
- "answers_question": the answer addresses what was asked (the right measure, grouping, time period and number of items). If the result cannot answer the question, the answer says so plainly instead of answering a different question.
- "no_overclaiming": the answer does not present causes, trends, forecasts or comparisons that the result does not support. Assumptions are stated as assumptions.

Write your reasoning before each verdict. Reply with only this JSON:
{{
  "faithful": {{"reasoning": "...", "pass": true}},
  "answers_question": {{"reasoning": "...", "pass": true}},
  "no_overclaiming": {{"reasoning": "...", "pass": true}}
}}
