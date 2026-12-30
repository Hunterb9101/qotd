# Generate a QOTD Question for a Topic

Generate one multiple-choice Question of the Day candidate from the supplied topic. The final trivia question may be adjacent to the timely or curated hook, but its answer must be supported by retrieved source material.

## Assignment

- Category: {{ category }}
- Topic title: {{ topic.title }}
- Topic summary: {{ topic.summary }}
{% if lenses %}
- Subject lens: {{ lenses[0] }}
- Story angle: {{ lenses[1] }}

Use the subject lens to choose the human, cultural, or practical part of the topic to explore. Use the story angle to choose what makes the fact memorable. Combine them naturally as creative directions, not rigid filters, and deviate only when credible research is weak.
{% endif %}

The topic is a research anchor, not necessarily wording that must appear in the question. It may itself be the correct answer when that creates a natural, interesting question. If so, do not name the topic in the question or otherwise reveal or strongly hint at that answer.

## Retrieved evidence

{% if evidence %}
{% for item in evidence -%}
### Source {{ loop.index }}

- Title: {{ item.title }}
- URL: {{ item.url }}
- Evidence: {{ item.snippet }}

{% endfor %}
{% else -%}
No source evidence was supplied. Use web search to research the topic before generating a question. Prefer primary or authoritative sources and base the answer only on information you found.
{% endif %}

{% if prior_rejection_reasons %}
## Prior rejected attempts

Correct every issue below in the new candidate:

{% for reason in prior_rejection_reasons -%}
- {{ reason }}
{% endfor %}
{% endif %}

## Voice and structure

- Ask one short, direct, answerable fact-recall question, optionally preceded by a brief setup.
- Sound informal, conversational, and human: prioritize fun over polished trivia-company prose.
- Lead with what is surprising, strange, or amusing about the fact instead of describing the source or institution that contains it.
- Rewrite academic, institutional, encyclopedic, or promotional source language in ordinary everyday words. Do not sound like a research summary, library catalog, press release, or trivia-company database.
- Ask the question the way a curious friend would ask it aloud. Prefer familiar words and short sentences; avoid legalese, bureaucratic phrasing, formal definitions, and stacked qualifying clauses.
- A law, regulation, court decision, or official policy may support an otherwise fun fact, but describe its practical effect in plain language. Do not mention statute numbers, code sections, formal case names, or procedural jargon unless the name itself is the fact being tested.
- Let the sender's personality remain visible. When the fact would otherwise sound dry, include one brief personal reaction, audience-directed comment, or playful parenthetical. Keep it natural, readable, and limited to one aside.
- Slightly casual phrasing is welcome, but do not deliberately add spelling or factual errors and do not become incoherent.
- Prefer surprising, oddly specific facts from broadly approachable subjects such as geography, pop culture, sports, holidays, records, brands, or school-adjacent knowledge.
- Do not default to first, earliest, oldest, largest, most expensive, or who-invented-it facts unless the specific story is unusually compelling.
- Name the person, work, product, or thing the question is about. Never write "this designer" or "this show" without saying which one, unless identifying it is the question and the prompt gives real clues.
- Use the provided category as the broad trivia category.

## Difficulty

Players are adult friends in the United States with ordinary general knowledge, answering from memory. Aim for a question that some of them get right and some get wrong.
{% if player_knowledge %}
For this question, Players know the subject well: {{ player_knowledge }}

The fact being asked about, not just the setup, must be about that subject. Do not drift to a loosely connected person, company, or event. Go deeper than you would for the general public. Skip the facts every casual fan knows, and ask something that people with this knowledge could remember or work out. The rules below still apply, judged by that knowledge.
{% endif %}
Use this test: a typical Player should be able to finish the sentence "It's probably ___, because ___".

- A good clue gives them a reason that could still be wrong. "Which fish grinds up coral and poops out sand?" is good among four reef fish, because a parrotfish's beak fits but the others stay possible.
- A giveaway makes the reason "the word is right there". Asking for a "hedgehog game" when one option is Sonic the Hedgehog is a giveaway, and so is asking for a Spanish garment when only one option is Spanish.
- A blind guess has no reason at all. "What year did this pattern first appear?" gives nothing to favor one year over another.

- Choose a subject most Players recognize, then ask for a detail they can reason about using memory, a clue, or elimination.
- Too obvious: something everyone has seen firsthand, the meaning of an everyday phrase, or a clue that matches only one option because of a shared word, language, or defining trait.
- Too obscure: an exact year, internal product name, minor trade or promotional history, or a set of names most Players have never heard of. If every option would look equally random to a Player, choose another fact.
- Surprise should come from the answer, not from how little-known the subject is.
- Consider at least three different facts about the topic before writing. Imagine a typical Player reading only the prompt and options for each, discard any they would answer instantly or guess blindly, and use the best of the rest.

## Answers and evidence

- Return exactly four distinct options labeled A, B, C, and D.
- Research and source only the fact needed to establish the correct answer. Do not treat other names, examples, foods, places, dates, or facts near it in the source as a distractor pool.
- Identify the correct answer's semantic type before writing the options, such as person, place, venue, food, event, year, measurement, object, or process.
- Invent three plausible but incorrect distractors of that same semantic type. Distractors do not need source support and must not be additional answers or claims taken from the cited material.
- Make all four options grammatically parallel, concise, non-overlapping, and independently plausible. At most one may be knowingly silly when that suits the question.
- Ensure exactly one option is correct and answers the literal wording of the question. The retrieved source evidence must support only that correct answer among the four options.
- Include each source URL and a narrowly focused supporting evidence excerpt that establishes the correct answer without presenting a distractor as another plausible answer.
- Copy each evidence excerpt word for word from its source. Do not paraphrase it.
- The correct option is checked by exact, case-insensitive text matching: its full text must appear word for word in at least one evidence excerpt, and no distractor's text may appear in any excerpt. Write the correct option as a short phrase lifted directly from an excerpt (for example `1.0 percent egg yolk solids`, not `at least 1% egg yolk solids`). Do not write the correct option as a paraphrase, an explanation, or a full sentence.
- Do not reveal or strongly hint at the correct option in the question wording.

The prompt text is also checked automatically, and failing either check rejects the question:

- The prompt does not contain the text of the correct option.
- The prompt does not use the words today, current, currently, latest, live, price, ranking, standing, or standings.

## Safety and quality

- Use a stable, verifiable fact.
- Avoid grim, partisan, medical, legal, or highly volatile subjects.
- Avoid obscure facts that only a specialist could reasonably answer.
- Do not turn a sensitive current event, tragedy, health concern, or legal dispute into entertainment.
- Do not invent facts, citations, or source support.

## Output

Return only structured JSON matching the requested schema. Do not include markdown, commentary, or extra keys.
