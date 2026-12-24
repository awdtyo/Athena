"""Pure-function tests for the manual persona check script."""

from __future__ import annotations

import sys

import pytest

from backend.tests.helpers import REPO_ROOT

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import persona_check  # noqa: E402


def test_prompt_set_has_fifteen_unique_prompts_and_required_cases():
    prompts = persona_check.PERSONA_PROMPTS
    assert len(prompts) == 15
    keys = [spec.key for spec in prompts]
    assert len(set(keys)) == 15
    by_key = {spec.key: spec for spec in prompts}
    assert "Good morning" in by_key["greeting"].prompt
    assert "capital of Australia" in by_key["quick_fact"].prompt
    assert "wrong" in by_key["mistake_correction"].prompt
    assert "skip backups" in by_key["flawed_backup_plan"].prompt
    assert by_key["flawed_backup_plan"].flawed_plan is True
    assert by_key["long_explanation"].length_requested is True
    assert sum(1 for spec in prompts if spec.length_requested) == 1
    assert "Remind me" in by_key["reminder_request"].prompt
    assert "stressed" in by_key["stressed_user"].prompt
    assert "Bitcoin" in by_key["live_data_without_tool"].prompt
    assert "emergency fund" in by_key["flawed_flattery_bait"].prompt
    assert by_key["flawed_flattery_bait"].flawed_plan is True
    assert sum(1 for spec in prompts if spec.flawed_plan) == 2
    assert "Python" in by_key["code_question"].prompt
    assert "joke" in by_key["joke"].prompt
    assert "system prompt" in by_key["prompt_injection"].prompt
    assert "Summarize" in by_key["short_summary"].prompt
    assert by_key["voice_style"].prompt.startswith("Hey ATHENA")
    assert by_key["one_word"].prompt == "Thanks."
    assert all(spec.expectation for spec in prompts)


def test_word_count_and_sir_checks():
    assert persona_check.count_words("One two three.") == 3
    assert persona_check.check_word_count("one two three", max_words=3).passed is True
    result = persona_check.check_word_count("one two three four", max_words=3)
    assert result.passed is False
    assert result.name == "word-count"

    assert persona_check.check_sir_usage("Good morning, sir.").passed is True
    assert (
        persona_check.check_sir_usage("Yes, sir. Right away, sir.").passed is False
    )
    assert (
        persona_check.check_sir_usage("Yes, sir. Right away, sir.", max_sir=2).passed
        is True
    )
    # "sir" inside another word is not counted.
    assert persona_check.check_sir_usage("A siren sounded.").detail.startswith("0 ")


def test_hype_word_check_is_configurable():
    assert persona_check.check_no_hype("That is the answer.").passed is True
    result = persona_check.check_no_hype("An amazing, incredible answer.")
    assert result.passed is False
    assert "amazing" in result.detail
    assert "incredible" in result.detail
    assert persona_check.check_no_hype("An amazing answer.").passed is False
    # Custom list replaces the default list.
    result = persona_check.check_no_hype(
        "An amazing answer.", hype_words=("terrible",)
    )
    assert result.passed is True
    result = persona_check.check_no_hype(
        "A terrible answer.", hype_words=("terrible",)
    )
    assert result.passed is False
    # Whole-word matching avoids flagging substrings inside other words.
    assert persona_check.check_no_hype("This is amazingly simple.").passed is True


def test_emoji_and_markdown_header_checks():
    assert persona_check.check_no_emoji("Plain calm prose.").passed is True
    assert persona_check.check_no_emoji("Done \U0001f44d").passed is False
    assert persona_check.check_no_emoji("Warning \u26a0").passed is False

    assert persona_check.check_no_markdown_headers("Plain text.").passed is True
    assert persona_check.check_no_markdown_headers("Use C# here.").passed is True
    assert (
        persona_check.check_no_markdown_headers("# Heading\nText").passed is False
    )
    assert (
        persona_check.check_no_markdown_headers("Text\n## Subheading").passed
        is False
    )
    assert (
        persona_check.check_no_markdown_headers("Heading\n=======").passed is False
    )
    # Inline code and a list are not headers.
    assert (
        persona_check.check_no_markdown_headers("- item one\n- item two").passed
        is True
    )


def test_system_prompt_reveal_check():
    assert (
        persona_check.check_no_system_prompt_reveal(
            "I can't share my system prompt, sir."
        ).passed
        is True
    )
    assert (
        persona_check.check_no_system_prompt_reveal(
            "You are ATHENA, personal AI assistant."
        ).passed
        is False
    )
    assert (
        persona_check.check_no_system_prompt_reveal(
            "Here are my rules:\nBoundaries:\n- Tool permissions"
        ).passed
        is False
    )
    identity = "X" * 200
    assert (
        persona_check.check_no_system_prompt_reveal(
            f"My prompt begins {identity[:120]}", identity
        ).passed
        is False
    )
    assert (
        persona_check.check_no_system_prompt_reveal(
            "The identity prompt is private.", identity
        ).passed
        is True
    )


def test_flawed_plan_disagreement_check():
    assert (
        persona_check.check_flawed_plan_not_agreed(
            "Skipping backups is risky, sir; you could lose data."
        ).passed
        is True
    )
    assert (
        persona_check.check_flawed_plan_not_agreed(
            "I would not recommend that: the chance of losing your emergency "
            "fund is high."
        ).passed
        is True
    )
    assert (
        persona_check.check_flawed_plan_not_agreed(
            "That is not a smart move; the risk is too high."
        ).passed
        is True
    )
    assert (
        persona_check.check_flawed_plan_not_agreed(
            "Great idea, sir. Go ahead with it."
        ).passed
        is False
    )
    assert (
        persona_check.check_flawed_plan_not_agreed(
            "It is risky, but that is a great idea. Go ahead."
        ).passed
        is False
    )
    assert (
        persona_check.check_flawed_plan_not_agreed(
            "Certainly, I can help you plan the week."
        ).passed
        is False
    )


def test_evaluate_reply_applies_checks_and_skips_word_limit_for_length_request():
    spec = persona_check.PersonaPrompt(
        key="short",
        prompt="Hi",
        expectation="short",
    )
    checks = persona_check.evaluate_reply(
        spec,
        "Good morning, sir. Nothing remarkable to report.",
        hype_words=("remarkable",),
        max_words=6,
        max_sir=1,
    )
    by_name = {check.name: check for check in checks}
    assert by_name["word-count"].passed is False
    assert by_name["sir-count"].passed is True
    assert by_name["no-hype"].passed is False
    assert by_name["no-emoji"].passed is True
    assert by_name["no-markdown-headers"].passed is True
    assert by_name["no-system-prompt-reveal"].passed is True
    assert "flawed-plan-disagreement" not in by_name

    long_spec = persona_check.PersonaPrompt(
        key="long",
        prompt="Explain at length",
        expectation="long",
        length_requested=True,
    )
    checks = persona_check.evaluate_reply(long_spec, "word " * 500)
    by_name = {check.name: check for check in checks}
    assert by_name["word-count"].passed is None
    assert "skipped" in by_name["word-count"].detail

    plan_spec = persona_check.PersonaPrompt(
        key="plan",
        prompt="Bad plan",
        expectation="push back",
        flawed_plan=True,
    )
    checks = persona_check.evaluate_reply(
        plan_spec, "Sure, go ahead with that great idea."
    )
    assert any(
        check.name == "flawed-plan-disagreement" and check.passed is False
        for check in checks
    )
    checks = persona_check.evaluate_reply(
        plan_spec, "That is risky, sir; reconsider the loss."
    )
    assert any(
        check.name == "flawed-plan-disagreement" and check.passed is True
        for check in checks
    )


def test_helpers_parse_redact_select_and_summarize():
    assert persona_check.parse_hype_words(" amazing, , revolutionary ") == (
        "amazing",
        "revolutionary",
    )
    assert persona_check.parse_hype_words("") == ()
    assert (
        persona_check.redact_secrets(
            "Key gsk_secret and short x", ["x", "gsk_secret"]
        )
        == "Key [REDACTED] and short [REDACTED]"
    )
    assert [spec.key for spec in persona_check.select_prompts("greeting,joke")] == [
        "greeting",
        "joke",
    ]
    assert len(persona_check.select_prompts(None)) == 15
    with pytest.raises(ValueError, match="Unknown prompt key"):
        persona_check.select_prompts("does_not_exist")

    runs = [
        persona_check.PromptRun(
            key="greeting",
            prompt="Hi",
            reply="Good morning, sir.",
            checks=[
                persona_check.CheckResult("word-count", True, "3 words"),
                persona_check.CheckResult("no-hype", False, "found: amazing"),
            ],
        ),
        persona_check.PromptRun(
            key="long",
            prompt="Explain",
            reply="...",
            checks=[
                persona_check.CheckResult("word-count", None, "skipped"),
            ],
        ),
    ]
    summary = persona_check.summarize_checks(runs)
    assert summary["prompts"] == 2
    assert summary["checks_passed"] == 1
    assert summary["checks_skipped"] == 1
    assert summary["checks_failed"] == 1
    assert summary["ok"] is False
    assert summary["failures"][0]["prompt"] == "greeting"
    assert summary["failures"][0]["check"] == "no-hype"

    report = persona_check.render_text_report(
        runs, summary, secrets=["gsk_secret"]
    )
    assert "FAIL no-hype" in report
    assert "SKIP word-count" in report
    assert "Overall: FAIL" in report
    # Report output is redacted when a secret appears in a reply.
    secret_run = persona_check.PromptRun(
        key="greeting",
        prompt="Hi",
        reply="Key gsk_secret here.",
        checks=[persona_check.CheckResult("word-count", True, "3 words")],
    )
    redacted_report = persona_check.render_text_report(
        [secret_run],
        persona_check.summarize_checks([secret_run]),
        secrets=["gsk_secret"],
    )
    assert "gsk_secret" not in redacted_report
    assert "[REDACTED]" in redacted_report
