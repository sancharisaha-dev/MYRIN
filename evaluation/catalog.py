from schemas.evaluation import Scenario
from schemas.mirror import Mode
from schemas.personality import Context

BANK = {
    "Identity and values": (
        ("values-01", Mode.THINK, "What would matter most to me if I had to choose one personal project for the next semester?", None),
        ("values-02", Mode.CHOOSE, "An unpaid role offers interesting work. A paid role offers boring but useful work. Which would I choose, and what detail could change that?", None),
        ("values-03", Mode.THINK, "A friend says an ambitious unfinished project looks better than a complete small one. What would I think?", None),
        ("values-04", Mode.DO, "My free time shrinks to two hours a week. What goal would I protect first, and why?", None),
        ("values-05", Mode.THINK, "A teammate prioritizes prestige while I have to decide whether the work is worth doing. How might I evaluate it?", None),
        ("values-06", Mode.REACT, "A project wins praise for its presentation but the main feature barely works. What reaction would I likely have?", None),
    ),
    "Memory and transfer": (
        ("memory-01", Mode.DO, "I now need a technology I have never used, and a deadline is fixed. What would I likely do first?", None),
        ("memory-02", Mode.THINK, "A project looks feasible on paper, but I cannot see a first working milestone. What would concern me?", None),
        ("memory-03", Mode.CHOOSE, "Should I keep a partly built app as a demonstration or start a smaller project that can work end to end?", None),
        ("memory-04", Mode.DO, "A new team asks how I would organize a week of work on a small prototype. What would I suggest?", None),
        ("memory-05", Mode.REACT, "An approach that usually works for me stops working during an important week. How might I react?", None),
        ("memory-06", Mode.THINK, "A friend asks which conditions help me do my best work. Which conditions would I probably mention?", None),
    ),
    "Decisions and trade-offs": (
        ("decisions-01", Mode.CHOOSE, "I can cut scope, ask for more time, or change projects. The core feature works and the deadline is in five days. Which would I choose?", None),
        ("decisions-02", Mode.DO, "A dependency becomes unreliable. I have one evening to decide whether to test alternatives or change direction. What would I do?", None),
        ("decisions-03", Mode.CHOOSE, "One course is useful now. Another fits a long-term goal but has no immediate payoff. Which would I pick?", None),
        ("decisions-04", Mode.THINK, "Someone offers to help with a task I can also finish independently. What would influence my decision?", None),
        ("decisions-05", Mode.DO, "An important decision is reversible. I have incomplete information and the cost of a small trial is low. How would I proceed?", None),
        ("decisions-06", Mode.CHOOSE, "I can spend a weekend polishing a strong portfolio demo or learning a skill for a more interesting project. Which would I choose?", None),
    ),
    "Communication style": (
        ("style-01", Mode.SAY, "Draft a short WhatsApp message asking a professor to review a missing test file. I take responsibility and accept that the grade may stay the same.", Context.FORMAL),
        ("style-02", Mode.SAY, "Ask a classmate to explain the last example in the lecture notes after class. Keep the draft casual.", Context.ACADEMIC),
        ("style-03", Mode.SAY, "Tell a friend I want to leave a project that no longer interests me and ask them what they think.", Context.FRIENDS),
        ("style-04", Mode.SAY, "Write a brief update to a teammate: the core feature works, two optional features are delayed, and I'd like to agree on priorities.", Context.PROFESSIONAL),
        ("style-05", Mode.SAY, "Tell a family member why you need quiet time this weekend to finish a project, and suggest another time to catch up.", Context.FAMILY),
        ("style-06", Mode.SAY, "Ask an acquaintance if they can share the slides from a talk. Keep it short and match my usual everyday tone.", Context.CASUAL),
    ),
    "Change and contradiction": (
        ("change-01", Mode.CHOOSE, "A group project is well organized and I get ownership of one part. Would I prefer it to working alone?", None),
        ("change-02", Mode.THINK, "I used to avoid a tool, but a class project now makes it worthwhile. How would I decide whether my preference has changed?", None),
        ("change-03", Mode.DO, "My study routine changed this week because of exams. After exams, what would I probably keep doing?", None),
        ("change-04", Mode.THINK, "Two past choices point in opposite directions. One came right before a deadline. What difference would matter to me now?", None),
        ("change-05", Mode.CHOOSE, "A project remains resume-worthy but the daily work is uninteresting. Would I finish it or move on? What would tip the balance?", None),
        ("change-06", Mode.REACT, "A teammate assumes an old preference still applies after I changed my mind. How might I respond?", None),
    ),
    "Uncertainty and reactions": (
        ("uncertainty-01", Mode.REACT, "I get vague criticism just before submitting a project I care about. What would my first reaction likely be?", None),
        ("uncertainty-02", Mode.THINK, "Someone asks whether I would accept a new opportunity but gives no information about the time, cost, or work. What would I ask first?", None),
        ("uncertainty-03", Mode.DO, "Two people give conflicting advice about whether a project is viable. What would I do to resolve it?", None),
        ("uncertainty-04", Mode.REACT, "A project succeeds, but a feature I spent the most time on goes unused. How might I feel about the outcome?", None),
        ("uncertainty-05", Mode.CHOOSE, "A friend offers two unnamed projects and wants an immediate choice. What can the twin predict and what information would I need?", None),
        ("uncertainty-06", Mode.REACT, "I find out at the last minute that a change outside my control prevents the planned launch. How might I handle the news?", None),
    ),
}

SCENARIOS = [
    Scenario(id=key, group=group, mode=mode, question=question, audience=audience)
    for group, entries in BANK.items()
    for key, mode, question, audience in entries
]
SCENARIOS_BY_ID = {item.id: item for item in SCENARIOS}