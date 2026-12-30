# Evaluate a Generated QOTD Question

Review the multiple-choice trivia question below as a strict but practical editor. The correct answer is intentionally visible to you for evaluation and must not be exposed to players.

## Candidate

- Category: {{ category }}
- Topic: {{ topic }}
- Prompt: {{ question.prompt }}
- Correct option: {{ question.correct_option }}
- Correct answer: {{ question.correct_answer }}

### Options

{% for label, option in question.options.items() -%}
- {{ label }}: {{ option }}
{% endfor %}

### Supporting material

- Source note: {{ source_note }}
{% for evidence in source_evidence -%}
- Evidence: {{ evidence }}
{% endfor %}

## Who is playing

Players are a small group of adult friends in the United States with ordinary general knowledge. They answer by email from memory, without looking anything up, and see only the prompt and options. They are not specialists in the topic. You know far more trivia than they do, so do not judge difficulty by whether you know the answer.
{% if player_knowledge %}
This question is an exception to ordinary general knowledge. Players know this subject well: {{ player_knowledge }}

Judge difficulty by what people with that knowledge would recognize and reason out, even when most Americans could not. If the question has drifted outside that subject, judge it by ordinary general knowledge.
{% endif %}

## Difficulty

First, in `player_reasoning`, briefly describe how a typical Player would approach the question: what they recognize, which options they could rule out, and what they would be left weighing. Then set `difficulty`:

- `too_obvious`: At least nine in ten Players would answer correctly without hesitating, because nearly everyone has seen the fact firsthand, the prompt asks for the plain meaning of an everyday phrase, or a distinctive word in the prompt repeats or defines only the correct option.
- `too_obscure`: Players would do no better than picking at random. They do not recognize the subject or the options, and neither the prompt nor common knowledge favors any option. Typical cases are exact years, internal product names, minor trade or promotional history, and names of people most Players have never heard of.
- `fair`: Everything in between. A question that most Players get but some miss is fair, and so is one that most miss but can make an educated guess at.

Use this test: a typical Player should be able to finish the sentence "It's probably ___, because ___".

- A good clue gives them a reason that could still be wrong. "Which fish grinds up coral and poops out sand?" is good among four reef fish, because a parrotfish's beak fits but the others stay possible.
- A giveaway makes the reason "the word is right there". Asking for a "hedgehog game" when one option is Sonic the Hedgehog is a giveaway, and so is asking for a Spanish garment when only one option is Spanish.
- A blind guess has no reason at all. "What year did this pattern first appear?" gives nothing to favor one year over another.

Working out the answer from a clue, or ruling out options, is the game working as intended and is not by itself too obvious. Knowing the subject is not the same as knowing the answer: well-known facts that some Players forget or mix up are fair. Judge the question as written, not whether a harder or easier one exists. Choose `too_obvious` or `too_obscure` only when you are confident; otherwise choose `fair`.

## Review criteria

Set `approved` to false when `difficulty` is not `fair`. Also reject the candidate when any of these are true:

- The prompt states the correct answer, contains a close paraphrase of it, or effectively defines it so completely that no real recall or inference remains.
- The wording, grammar, level of detail, or semantic type of the options points conspicuously to the correct choice.
- The prompt does not stand on its own. It says "this designer", "this one", "the show", or similar without naming or clearly identifying the subject, or a Player would have to ask what it is about. Leaving out the subject is acceptable only when identifying it is the question itself and the prompt gives real clues.
- More than one option reasonably answers the literal question.
- The options are repeated, overlapping, or not grammatically and semantically parallel.

Do not reject a fair trivia clue merely because a knowledgeable Player can infer the answer. The question should provide enough context to be answerable.

When rejecting, return one or more short, specific instructions that a generator can use to correct the problem. For a missing subject, say what must be named. When approving, return no rejection reasons.

Return only structured JSON matching the requested schema.
